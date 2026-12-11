param(
    [string]$GameRoot = ((Get-Content -LiteralPath (Join-Path (Split-Path -Parent $PSScriptRoot) 'local_settings.json') -Raw | ConvertFrom-Json).game_root),
    [string]$ClientRoot = (Join-Path (Split-Path -Parent $PSScriptRoot) 'client'),
    [ValidateSet('skip','pending','replay')][string]$Tutorials = 'skip'
)
$ErrorActionPreference = 'Stop'
$python = (Get-Command python.exe -ErrorAction Stop).Source
$script = Join-Path (Split-Path -Parent $PSScriptRoot) 'servidor\main.py'
$labExe = Join-Path $ClientRoot 'LoveRitmo.exe'
$labXm = Join-Path $ClientRoot 'XIGNCODE\xm.exe'
if (-not (Test-Path -LiteralPath $ClientRoot)) {
    & (Join-Path $PSScriptRoot 'prepare_client.ps1') -GameRoot $GameRoot -Destination $ClientRoot
}
& (Join-Path $PSScriptRoot 'activate_audio_overlay.ps1') -GameRoot $GameRoot -ClientRoot $ClientRoot
& $python (Join-Path $PSScriptRoot 'apply_lab_patch.py') (Join-Path $GameRoot 'LoveRitmo.exe') (Join-Path $ClientRoot 'LoveRitmo.exe')
if ($LASTEXITCODE -ne 0) { throw 'Laboratory patch validation failed.' }
$listener = Get-NetTCPConnection -LocalAddress '127.0.0.1' -LocalPort 16101 -State Listen -ErrorAction SilentlyContinue
if ($listener) {
    $existing = Get-CimInstance Win32_Process -Filter "ProcessId = $($listener.OwningProcess)"
    if ($existing.CommandLine -notlike ('*"' + $script + '"*')) { throw 'El puerto 16101 pertenece a otro servidor. Cierra ese servidor antes de iniciar este laboratorio.' }
    $latestSource = (Get-ChildItem -LiteralPath (Join-Path (Split-Path -Parent $PSScriptRoot) 'servidor') -Filter '*.py' -File -Recurse | Sort-Object LastWriteTime -Descending | Select-Object -First 1).LastWriteTime
    $catalog = Get-Item -LiteralPath (Join-Path (Split-Path -Parent $PSScriptRoot) 'data\music-catalog.json') -ErrorAction SilentlyContinue
    if ($catalog -and $catalog.LastWriteTime -gt $latestSource) { $latestSource = $catalog.LastWriteTime }
    if ($latestSource -gt $existing.CreationDate -or $existing.CommandLine -notlike ('*--tutorials ' + $Tutorials + '*')) {
        Get-CimInstance Win32_Process -Filter "Name = 'LoveRitmo.exe' OR Name = 'xm.exe'" | Where-Object { $_.ExecutablePath -in @($labExe, $labXm) } | ForEach-Object { Stop-Process -Id $_.ProcessId -ErrorAction SilentlyContinue }
        Stop-Process -Id $existing.ProcessId
        $listener = $null
        Start-Sleep -Milliseconds 500
    }
}
if (-not $listener) {
    $logs = Join-Path (Split-Path -Parent $PSScriptRoot) 'evidence'
    New-Item -ItemType Directory -Path $logs -Force | Out-Null
    $log = Join-Path $logs 'runtime-server.ndjson'
    Start-Process -FilePath $python -ArgumentList @(('"' + $script + '"'), '--log', ('"' + $log + '"'), '--media-root', ('"' + (Join-Path $ClientRoot 'MediaPath') + '"'), '--tutorials', $Tutorials) -WorkingDirectory (Split-Path -Parent $PSScriptRoot) -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logs 'server-stdout.log') -RedirectStandardError (Join-Path $logs 'server-stderr.log') | Out-Null
    $ready = $false
    for ($attempt = 0; $attempt -lt 40; $attempt++) {
        Start-Sleep -Milliseconds 250
        $opened = @(Get-NetTCPConnection -LocalAddress '127.0.0.1' -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.LocalPort -in 16101,16102,16180 })
        if (@($opened.LocalPort | Sort-Object -Unique).Count -eq 3) { $ready = $true; break }
    }
    if (-not $ready) { throw 'Local server did not become ready. Inspect evidence/server-stderr.log.' }
}
$running = Get-CimInstance Win32_Process -Filter "Name = 'LoveRitmo.exe'" | Where-Object { $_.ExecutablePath -eq (Join-Path $ClientRoot 'LoveRitmo.exe') }
if (-not $running) { & (Join-Path $PSScriptRoot 'run_client.ps1') -ClientRoot $ClientRoot }
else { & (Join-Path $PSScriptRoot 'start_diagnostics.ps1') -ClientProcessId ($running | Select-Object -First 1).ProcessId -ClientRoot $ClientRoot }
