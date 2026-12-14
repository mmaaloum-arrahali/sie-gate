param(
    [ValidateSet('Launch', 'Verify')][string]$Mode = 'Launch',
    [string]$Root = (Split-Path -Parent $PSScriptRoot)
)

# Keep paths as arguments throughout: a consultant's folder may contain spaces,
# apostrophes or shell metacharacters. No path is inserted into executable code.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$OutputEncoding = [Console]::OutputEncoding

function Write-IPBoxProgress {
    param([string]$Message, [string]$LogPath)
    Write-Host $Message
    Add-Content -LiteralPath $LogPath -Value $Message -Encoding UTF8
}

function Test-IPBoxPython {
    param([string]$Executable, [string[]]$Arguments = @(), [string]$LogPath)
    $probe = "import sys; assert sys.version_info >= (3,10), 'Python 3.10+ requis'; import json, sqlite3, ssl, urllib.request, http.server; print('IPBOX_PYTHON_READY:%d.%d' % sys.version_info[:2])"
    try {
        # PS 5.1 represents native stderr as ErrorRecord objects. Preserve their
        # messages without turning a diagnostic line into a terminating error.
        $ErrorActionPreference = 'Continue'
        $output = @(& $Executable @Arguments -c $probe 2>&1 | ForEach-Object { $_.ToString() })
        $code = $LASTEXITCODE
        if ($LogPath) {
            Add-Content -LiteralPath $LogPath -Value (@("Interpreteur : $Executable $Arguments", "Code : $code") + $output) -Encoding UTF8 -ErrorAction Stop
        }
        if ($code -ne 0) { return $false }
        foreach ($line in $output) {
            if ($line -match '^IPBOX_PYTHON_READY:(\d+)\.(\d+)$') {
                return ([int]$Matches[1] -gt 3 -or ([int]$Matches[1] -eq 3 -and [int]$Matches[2] -ge 10))
            }
        }
    } catch {
        if ($LogPath) { Add-Content -LiteralPath $LogPath -Value $_.Exception.Message -Encoding UTF8 }
    }
    return $false
}

function Remove-IPBoxPreparationPath {
    param([string]$Path, [string]$RuntimeRoot)
    $absolute = [IO.Path]::GetFullPath($Path)
    $boundary = [IO.Path]::GetFullPath($RuntimeRoot).TrimEnd('\') + '\'
    if (-not $absolute.StartsWith($boundary, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Chemin de nettoyage hors du dossier runtime : $absolute"
    }
    if (Test-Path -LiteralPath $absolute) {
        Remove-Item -LiteralPath $absolute -Recurse -Force -ErrorAction Stop
    }
}

function Set-IPBoxPythonPath {
    param([string]$Path, [string]$ApplicationRoot, [string]$StdlibPath = 'python312.zip')
    # Windows PowerShell's UTF8 encoding adds a BOM, which CPython interprets
    # as part of the first path in ._pth and can no longer import encodings.
    [IO.File]::WriteAllLines($Path, @($StdlibPath, '.', $ApplicationRoot, 'import site'), (New-Object System.Text.UTF8Encoding($false)))
}

function Move-IPBoxRuntimeDirectory {
    param([string]$Source, [string]$Destination)
    $absoluteSource = [IO.Path]::GetFullPath($Source)
    $absoluteDestination = [IO.Path]::GetFullPath($Destination)
    if ([IO.Path]::GetDirectoryName($absoluteSource) -ne [IO.Path]::GetDirectoryName($absoluteDestination)) {
        throw 'Le remplacement du composant doit rester dans le meme dossier runtime.'
    }
    # Windows scanners can briefly hold the just-executed interpreter or DLLs.
    # Retry a sibling rename for at most 2.7 seconds, preserving the last error.
    for ($attempt = 0; $attempt -lt 10; $attempt++) {
        try {
            Rename-Item -LiteralPath $absoluteSource -NewName ([IO.Path]::GetFileName($absoluteDestination)) -ErrorAction Stop
            return
        } catch {
            if ($attempt -eq 9) { throw }
            Start-Sleep -Milliseconds 300
        }
    }
}

function Install-IPBoxPython {
    param(
        [string]$Root,
        [string]$LogPath,
        [string]$DownloadUri = 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip'
    )
    $Root = [IO.Path]::GetFullPath($Root)
    $runtimeRoot = Join-Path $Root 'runtime'
    New-Item -ItemType Directory -Path $runtimeRoot -Force | Out-Null
    $token = [Guid]::NewGuid().ToString('N')
    $archivePath = Join-Path $runtimeRoot ".python-$token.zip"
    $staging = Join-Path $runtimeRoot ".python-$token"
    $destination = Join-Path $runtimeRoot 'python'
    $backup = Join-Path $runtimeRoot ".python-backup-$token"
    $step = 'Telechargement'
    try {
        Write-IPBoxProgress "[1/4] Telechargement du composant Python : $DownloadUri (patientez)..." $LogPath
        # Keep standard progress visible and report HTTP/proxy/TLS failures.
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest -UseBasicParsing -Uri $DownloadUri -OutFile $archivePath -TimeoutSec 120 -ErrorAction Stop | Out-Null
        $step = "Validation de l'archive"
        $size = (Get-Item -LiteralPath $archivePath).Length
        Write-IPBoxProgress "[2/4] Validation de l'archive telechargee ($size octets)..." $LogPath
        if ($size -eq 0) { throw 'Archive vide.' }
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $archive = [IO.Compression.ZipFile]::OpenRead($archivePath)
        try {
            $names = @{}
            foreach ($entry in $archive.Entries) {
                $name = $entry.FullName.Replace('\', '/')
                if ($name.StartsWith('/') -or $name.Contains(':') -or (($name -split '/') -contains '..')) {
                    throw "Chemin interdit dans l'archive : $name"
                }
                if ($names.ContainsKey($name)) { throw "Entree dupliquee dans l'archive : $name" }
                $names[$name] = $entry.Length
            }
            foreach ($required in @('python.exe', 'python312.dll', 'python312.zip', 'python312._pth')) {
                if (-not $names.ContainsKey($required) -or $names[$required] -le 0) {
                    throw "Fichier Python absent ou vide : $required"
                }
            }
        } finally { $archive.Dispose() }
        $step = 'Extraction'
        Write-IPBoxProgress '[3/4] Extraction dans un dossier temporaire...' $LogPath
        Expand-Archive -LiteralPath $archivePath -DestinationPath $staging -Force -ErrorAction Stop
        Set-IPBoxPythonPath -Path (Join-Path $staging 'python312._pth') -ApplicationRoot $Root
        $step = "Validation de l'interpreteur"
        Write-IPBoxProgress "[4/4] Validation de l'interpreteur Python 3.10+ et des modules requis..." $LogPath
        if (-not (Test-IPBoxPython -Executable (Join-Path $staging 'python.exe') -LogPath $LogPath)) {
            throw 'Le programme telecharge ne peut pas executer Python 3.10+ avec les modules requis. Voir le journal pour le detail.'
        }
        # Publish after validation; restore the previous runtime if the move fails.
        $step = 'Installation du composant valide'
        if (Test-Path -LiteralPath $destination) { Move-IPBoxRuntimeDirectory -Source $destination -Destination $backup }
        try { Move-IPBoxRuntimeDirectory -Source $staging -Destination $destination }
        catch {
            if (Test-Path -LiteralPath $backup) { Move-IPBoxRuntimeDirectory -Source $backup -Destination $destination }
            throw
        }
        Write-IPBoxProgress 'Composant Python local pret.' $LogPath
        return (Join-Path $destination 'python.exe')
    } catch {
        $detail = "$step : $($_.Exception.Message)"
        if ($step -eq 'Telechargement') { $detail += "`nSource : $DownloadUri" }
        Add-Content -LiteralPath $LogPath -Value $detail -Encoding UTF8
        throw $detail
    } finally {
        foreach ($temporary in @($archivePath, $staging)) {
            try { Remove-IPBoxPreparationPath -Path $temporary -RuntimeRoot $runtimeRoot }
            catch { Add-Content -LiteralPath $LogPath -Value "Nettoyage : $($_.Exception.Message)" -Encoding UTF8 }
        }
        if ((Test-Path -LiteralPath $destination) -and (Test-Path -LiteralPath $backup)) {
            try { Remove-IPBoxPreparationPath -Path $backup -RuntimeRoot $runtimeRoot }
            catch { Add-Content -LiteralPath $LogPath -Value "Ancien composant conserve : $backup" -Encoding UTF8 }
        }
    }
}

function Find-IPBoxPython {
    param([string]$Root, [string]$LogPath)
    $candidates = @(@{Executable=(Join-Path $Root 'runtime/python/python.exe'); Arguments=@()})
    foreach ($command in @(Get-Command python.exe -All -ErrorAction SilentlyContinue)) {
        if ($command.Path -and $command.Path -notmatch '\\WindowsApps\\') {
            $candidates += @{Executable=$command.Path; Arguments=@()}
        }
    }
    $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($launcher) { $candidates += @{Executable=$launcher.Path; Arguments=@('-3')} }
    foreach ($candidate in $candidates) {
        if ((Test-Path -LiteralPath $candidate.Executable -PathType Leaf) -and
            (Test-IPBoxPython -Executable $candidate.Executable -Arguments $candidate.Arguments -LogPath $LogPath)) {
            return $candidate
        }
    }
    Write-IPBoxProgress 'Python 3.10+ indisponible. Preparation du composant local...' $LogPath
    return @{Executable=(Install-IPBoxPython -Root $Root -LogPath $LogPath); Arguments=@()}
}

function Invoke-IPBoxApplication {
    param([string]$Root, [hashtable]$Runtime, [ValidateSet('Launch','Verify')][string]$Mode = 'Launch')
    $Root = [IO.Path]::GetFullPath($Root)
    foreach ($relative in @('data/logs', 'data/documents', 'data/sources')) {
        New-Item -ItemType Directory -Path (Join-Path $Root $relative) -Force | Out-Null
    }
    $journal = Join-Path $Root 'data/logs/launcher.log'
    $step = 'Diagnostic initial'
    if ($Mode -eq 'Verify') { $step = 'Verification complete' }
    Push-Location -LiteralPath $Root
    try {
        $prefix = @($Runtime.Arguments)
        $entrypoint = Join-Path $Root 'main.py'
        if ($Mode -eq 'Launch') {
            # The normal diagnostic opens/migrates SQLite. Check the existing
            # listener first so an old service never shares that database with
            # startup preparation from a different application version.
            $step = 'Verification du service actif'
            Write-IPBoxProgress "[$step] Controle de compatibilite..." $journal
            $ErrorActionPreference = 'Continue'
            $preflight = @(& $Runtime.Executable @prefix -X utf8 -u $entrypoint --launch-check --refresh-idle 2>&1 | ForEach-Object { $_.ToString() })
            $preflightCode = $LASTEXITCODE
            $ErrorActionPreference = 'Stop'
            if ($preflight.Count) { Add-Content -LiteralPath $journal -Value $preflight -Encoding UTF8 }
            if ($preflightCode -ne 0) {
                foreach ($line in $preflight) { Write-Host $line }
                throw "Le controle du service a retourne le code $preflightCode."
            }
            foreach ($line in $preflight) { Write-Host $line }
            $step = 'Diagnostic initial'
        }
        Write-IPBoxProgress "[$step] Controle en cours..." $journal
        $option = '--diagnostic'
        if ($Mode -eq 'Verify') { $option = '--verify' }
        $ErrorActionPreference = 'Continue'
        $output = @(& $Runtime.Executable @prefix -X utf8 -u $entrypoint $option 2>&1 | ForEach-Object { $_.ToString() })
        $code = $LASTEXITCODE
        $ErrorActionPreference = 'Stop'
        if ($output.Count) { Add-Content -LiteralPath $journal -Value $output -Encoding UTF8 }
        if ($code -ne 0 -or $Mode -eq 'Verify') {
            foreach ($line in $output) { Write-Host $line }
        } else {
            foreach ($line in $output) {
                if ($line -match '^\[(AVERTISSEMENT|ATTENTION)\]') { Write-Host $line }
            }
        }
        if ($code -ne 0) { throw "Le controle a retourne le code $code." }
        if ($Mode -eq 'Verify') {
            Write-Host "Journal : $journal"
            return 0
        }
        $step = "Ouverture de l'application"
        Write-IPBoxProgress 'Ouverture en cours...' $journal
        $ErrorActionPreference = 'Continue'
        & $Runtime.Executable @prefix -X utf8 -u $entrypoint 2>&1 | ForEach-Object {
            $line = $_.ToString()
            Write-Host $line
            try { Add-Content -LiteralPath $journal -Value $line -Encoding UTF8 -ErrorAction Stop } catch { Write-Warning "Journal temporairement indisponible : $journal" }
        }
        $code = $LASTEXITCODE
        $ErrorActionPreference = 'Stop'
        if ($code -ne 0) { throw "Le programme a retourne le code $code." }
        return 0
    } catch {
        Write-IPBoxProgress "[ERREUR] Etape : $step`n$($_.Exception.Message)" $journal
        Write-Host "Journal : $journal"
        Write-Host "Journal de demarrage : $(Join-Path $Root 'data/logs/startup.log')"
        return 1
    } finally { Pop-Location }
}

function Start-IPBox {
    param([string]$Root, [ValidateSet('Launch','Verify')][string]$Mode)
    $journal = Join-Path $Root 'data/logs/launcher.log'
    try {
        New-Item -ItemType Directory -Path (Split-Path -Parent $journal) -Force | Out-Null
        Add-Content -LiteralPath $journal -Value "`n=== $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') | $Mode ===" -Encoding UTF8
        Write-IPBoxProgress '[Environnement Python] Recherche de Python 3.10+...' $journal
        $runtime = Find-IPBoxPython -Root $Root -LogPath $journal
        return (Invoke-IPBoxApplication -Root $Root -Runtime $runtime -Mode $Mode)
    } catch {
        $message = "[ERREUR] Etape : Preparation de Python`n$($_.Exception.Message)"
        Write-Host $message
        Write-Host "Journal : $journal"
        if (Test-Path -LiteralPath (Split-Path -Parent $journal)) {
            Add-Content -LiteralPath $journal -Value $message -Encoding UTF8 -ErrorAction SilentlyContinue
        }
        return 1
    }
}

if ($MyInvocation.InvocationName -ne '.') {
    exit (Start-IPBox -Root $Root -Mode $Mode)
}
