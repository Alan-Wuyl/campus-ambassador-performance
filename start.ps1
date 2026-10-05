param([switch]$Lan, [switch]$NoBrowser, [int]$Port = 8765)
$ErrorActionPreference = 'Stop'
$projectRoot = $PSScriptRoot
$dataRoot = Join-Path $projectRoot 'data'
$runtimePython = Join-Path $env:USERPROFILE '.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe'
if (-not (Test-Path -LiteralPath $runtimePython)) {
    $pythonCommand = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($pythonCommand) { $runtimePython = $pythonCommand.Source }
    else { throw 'Python was not found. Install Python 3.12 and the packages in requirements.txt.' }
}
$baseUrl = "http://127.0.0.1:$Port"
$alreadyRunning = $false
$reachable = $false
try {
    $siteStatus = Invoke-RestMethod -Uri "$baseUrl/api/status" -TimeoutSec 2
    $reachable = $true
} catch { }
if ($reachable) {
    if ($siteStatus.service -eq 'campus-ambassador-local') { $alreadyRunning = $true }
    else { throw "Port $Port belongs to another application." }
}
if (-not $alreadyRunning) {
    New-Item -ItemType Directory -Path $dataRoot -Force | Out-Null
    $serverArgs = @('"' + (Join-Path $projectRoot 'app.py') + '"', '--data-dir', '"' + $dataRoot + '"', '--port', "$Port")
    if ($Lan) { $serverArgs += '--lan' }
    $serverProcess = Start-Process -FilePath $runtimePython -ArgumentList $serverArgs -WorkingDirectory $projectRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $dataRoot 'server-output.log') -RedirectStandardError (Join-Path $dataRoot 'server-error.log') -PassThru
    Set-Content -LiteralPath (Join-Path $dataRoot 'server.pid') -Value $serverProcess.Id -Encoding ascii
    $ready = $false
    for ($attempt = 0; $attempt -lt 25; $attempt++) {
        Start-Sleep -Milliseconds 400
        try { $siteStatus = Invoke-RestMethod -Uri "$baseUrl/api/status" -TimeoutSec 2; $ready = $true; break } catch { }
        if ($serverProcess.HasExited) { break }
    }
    if (-not $ready) { throw 'The server did not start. See data/server-error.log.' }
}
if ($alreadyRunning -and $Lan) {
    Write-Output 'If the server was started in local-only mode, stop it with Stop-Website.cmd before starting LAN mode.'
}
$openUrl = $baseUrl
$setupPath = Join-Path $dataRoot 'setup-key.txt'
if ($siteStatus.setup_required -and (Test-Path -LiteralPath $setupPath)) {
    $localSetupKey = (Get-Content -LiteralPath $setupPath -Raw).Trim()
    $openUrl = "$baseUrl/#setup?key=$localSetupKey"
}
if (-not $NoBrowser) { Start-Process -FilePath $openUrl }
Write-Output "Website is running: $baseUrl"
if ($Lan) { Write-Output 'LAN mode is enabled. Use this PC private IPv4 address with the same port from devices on the same trusted network.' }
