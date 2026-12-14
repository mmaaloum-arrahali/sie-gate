[CmdletBinding(SupportsShouldProcess = $true, ConfirmImpact = 'Medium')]
param()

$ErrorActionPreference = 'Stop'
$projectRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$manifestPath = Join-Path $projectRoot 'docs/audit-validation/maintenance-20261123/nettoyage.json'
if (-not (Test-Path -LiteralPath $manifestPath -PathType Leaf)) {
    Write-Host 'Aucun manifeste de nettoyage historique dans cette copie.'
    return
}
$manifest = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
$archivePath = Join-Path $projectRoot $manifest.archive
if ((Get-FileHash -LiteralPath $archivePath -Algorithm SHA256).Hash -ne $manifest.archive_sha256) {
    throw 'La sauvegarde compressee ne correspond plus a celle verifiee. Nettoyage interrompu.'
}

# Verifier tout le lot avant la premiere suppression. Un fichier modifie reste protege.
$targets = @()
foreach ($entry in $manifest.planned_removals) {
    $targetPath = [IO.Path]::GetFullPath((Join-Path $projectRoot $entry.path))
    if (-not $targetPath.StartsWith($projectRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Chemin hors du projet : $targetPath"
    }
    $relative = $entry.path.Replace('\', '/')
    $allowed = $relative -match '(^|/)__pycache__/[^/]+[.]pyc$' -or
        $relative -match '^data/backups/.+[.](db|db-shm|db-wal|json)$' -or
        ($relative -match '^docs/audit-validation/[^/]+/.+[.](png|pdf|db|db-shm|db-wal|csv|log)$' -and
         $relative -notmatch '^docs/audit-validation/(audit-complet-20261123|verification-corrections-digibot-20261123|sector-matching|maintenance-20261123)/')
    if (-not $allowed) { throw "Categorie non autorisee : $relative" }
    if (-not (Test-Path -LiteralPath $targetPath)) { continue }
    $file = Get-Item -LiteralPath $targetPath
    if ($file.PSIsContainer -or ($file.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Le chemin n'est pas un fichier ordinaire : $targetPath"
    }
    if ($file.Length -ne $entry.bytes -or
        (Get-FileHash -LiteralPath $targetPath -Algorithm SHA256).Hash -ne $entry.sha256) {
        throw "Fichier modifie depuis le manifeste ; il est conserve : $targetPath"
    }
    $targets += [PSCustomObject]@{ Path = $targetPath; Entry = $entry }
}

$deleted = @()
foreach ($target in $targets) {
    if ($PSCmdlet.ShouldProcess($target.Path, 'Supprimer cet artefact historique verifie')) {
        Remove-Item -LiteralPath $target.Path -Force -ErrorAction Stop
        $deleted += $target.Entry
    }
}
if (-not $WhatIfPreference) {
    $manifest.removed = @($manifest.removed) + $deleted
    $manifest.status = 'applied'
    $manifest.reason = 'Nettoyage execute par le lanceur local, pieces metier et rapports conserves.'
    $manifest | ConvertTo-Json -Depth 15 | Set-Content -LiteralPath $manifestPath -Encoding UTF8
}
$deletedBytes = ($deleted | Measure-Object -Property bytes -Sum).Sum
Write-Host ("Fichiers supprimes : {0} ; espace libere : {1:N2} Mio" -f $deleted.Count, ($deletedBytes / 1MB))
Write-Host 'Les PDF metier, les sources, le code, les tests et les audits courants sont conserves.'
