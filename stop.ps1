$ErrorActionPreference = 'Stop'
$pidPath = Join-Path $PSScriptRoot 'data/server.pid'
if (Test-Path -LiteralPath $pidPath) {
    $serverProcessId = [int](Get-Content -LiteralPath $pidPath -Raw).Trim()
    $serverDetails = Get-CimInstance Win32_Process -Filter "ProcessId = $serverProcessId" -ErrorAction SilentlyContinue
    $expectedApp = Join-Path $PSScriptRoot 'app.py'
    if ($serverDetails -and $serverDetails.CommandLine.Contains($expectedApp)) { Stop-Process -Id $serverProcessId }
    Remove-Item -LiteralPath $pidPath
}
Write-Output 'The campus performance website has stopped.'
