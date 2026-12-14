param([int]$ServicePid, [int]$Port, [string]$Workspace, [string]$Build)
$ErrorActionPreference = 'Stop'
$service = Get-Process -Id $ServicePid
try {
    # Pin the process handle before checking the listener to prevent PID reuse.
    $null = $service.Handle
    $listener = Get-NetTCPConnection -LocalPort $Port -State Listen
    if ($listener.Count -gt 1 -or $listener.OwningProcess -ne $ServicePid -or $service.ProcessName -notin @('python','pythonw')) {
        throw 'Le processus ne correspond pas au service Python attendu.'
    }
    $url = "http://127.0.0.1:$Port"
    $identity = Invoke-RestMethod "$url/api/health" -TimeoutSec 5
    if ($identity.application -ne 'sie-gate' -or $identity.workspace -ne $Workspace -or $identity.build -ne $Build -or $identity.pid -ne $ServicePid) {
        throw 'Le service a change pendant le controle.'
    }
    try {
        $activity = Invoke-RestMethod "$url/api/jobs" -TimeoutSec 10
    } catch {
        if ($_.Exception.Response.StatusCode.value__ -ne 401) { throw }
        $pin = $env:IPBOX_MANAGER_PIN
        if (-not $pin) {
            $pin = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot '../data/security/manager_pin.txt')
        }
        $body = @{user='manager';pin=$pin.Trim()} | ConvertTo-Json -Compress
        $session = Invoke-RestMethod "$url/api/auth/manager" -Method Post -Body $body -ContentType 'application/json' -TimeoutSec 5
        $headers = @{'X-IPBox-User'='manager';'X-IPBox-Session'=$session.token}
        $activity = Invoke-RestMethod "$url/api/jobs" -Headers $headers -TimeoutSec 10
    }
    if ($activity.jobs -isnot [array]) { throw 'Activite du service impossible a verifier.' }
    foreach ($job in $activity.jobs) {
        if ($job.analysis_status -in @('queued','analyzing')) {
            throw 'Analyse en cours ou en attente. Relancez IP Boussole apres sa fin.'
        }
    }
    $service.Kill()
    if (-not $service.WaitForExit(10000)) { throw 'Arret du service non confirme.' }
    Write-Output "Mise a jour : ancienne instance de cette copie arretee (PID $ServicePid)."
} finally {
    $service.Dispose()
}
