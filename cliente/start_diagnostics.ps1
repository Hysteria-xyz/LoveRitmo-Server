param(
    [int]$ClientProcessId = 0,
    [string]$ClientRoot = (Join-Path (Split-Path -Parent $PSScriptRoot) 'client')
)
$ErrorActionPreference = 'Stop'
if (-not $ClientProcessId) {
    $game = Get-CimInstance Win32_Process -Filter "Name = 'LoveRitmo.exe'" | Where-Object { $_.ExecutablePath -eq (Join-Path $ClientRoot 'LoveRitmo.exe') } | Select-Object -First 1
    if (-not $game) { throw 'No hay cliente de laboratorio abierto para registrar.' }
    $ClientProcessId = $game.ProcessId
}
$monitor = Join-Path $PSScriptRoot 'client_diagnostics.py'
$already = Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" | Where-Object { $_.CommandLine -like ('*"' + $monitor + '"*') -and $_.CommandLine -match ('--pid ' + $ClientProcessId + '(\s|$)') }
if ($already) { return }
$logs = Join-Path (Split-Path -Parent $PSScriptRoot) 'evidence'
New-Item -ItemType Directory -Path $logs -Force | Out-Null
$python = (Get-Command python.exe -ErrorAction Stop).Source
Start-Process -FilePath $python -ArgumentList @(('"' + $monitor + '"'), '--pid', $ClientProcessId, '--client-root', ('"' + $ClientRoot + '"')) -WorkingDirectory (Split-Path -Parent $PSScriptRoot) -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logs "monitor-$ClientProcessId-stdout.log") -RedirectStandardError (Join-Path $logs "monitor-$ClientProcessId-stderr.log") | Out-Null
