param(
    [Parameter(Mandatory=$true)][string]$ServerIp,
    [int]$LoginPort = 16101,
    [string]$Username = '',
    [string]$GameRoot = ((Get-Content -LiteralPath (Join-Path $PSScriptRoot 'local_settings.json') -Raw | ConvertFrom-Json).game_root),
    [string]$ClientRoot = (Join-Path $PSScriptRoot 'client')
)
# Modo cliente: conecta TU copia de laboratorio a un servidor privado remoto.
# No abre ningun puerto: la musica se sirve solo en 127.0.0.1 desde tu propia instalacion.
$ErrorActionPreference = 'Stop'
$parsed = $null
if (-not [System.Net.IPAddress]::TryParse($ServerIp, [ref]$parsed) -or $parsed.AddressFamily -ne 'InterNetwork') {
    throw 'La direccion del servidor debe ser una IPv4, por ejemplo 203.0.113.7'
}
if ($LoginPort -lt 1024 -or $LoginPort -gt 65535) { throw 'Puerto de login fuera de rango.' }
if ($Username -and $Username -notmatch '^[A-Za-z0-9_]{3,16}$') { throw 'Usuario: 3 a 16 letras, numeros o guion bajo.' }
$python = (Get-Command python.exe -ErrorAction Stop).Source
$labExe = Join-Path $ClientRoot 'LoveRitmo.exe'
if (-not (Test-Path -LiteralPath $ClientRoot)) {
    & (Join-Path $PSScriptRoot 'prepare_client.ps1') -GameRoot $GameRoot -Destination $ClientRoot
}
Get-CimInstance Win32_Process -Filter "Name = 'LoveRitmo.exe'" | Where-Object { $_.ExecutablePath -eq $labExe } | ForEach-Object { Stop-Process -Id $_.ProcessId }
& (Join-Path $PSScriptRoot 'activate_audio_overlay.ps1') -GameRoot $GameRoot -ClientRoot $ClientRoot
& $python (Join-Path $PSScriptRoot 'apply_lab_patch.py') (Join-Path $GameRoot 'LoveRitmo.exe') $labExe --server-ip $ServerIp
if ($LASTEXITCODE -ne 0) { throw 'No se pudo preparar el ejecutable para ese servidor.' }

# NetSetup.ini de la copia: direccion del servidor y usuario. La contrasena nunca se guarda aqui.
@"
[NETWORK]
IP=$ServerIp
PORT=$LoginPort

[USERINFO]
SN=1
ID=$Username
Pass=
Auto=0
"@ | Set-Content -LiteralPath (Join-Path $ClientRoot 'NetSetup.ini') -Encoding ascii

$logs = Join-Path $PSScriptRoot 'evidence'
New-Item -ItemType Directory -Path $logs -Force | Out-Null
$bkgScript = Join-Path $PSScriptRoot 'bkg_http.py'
$bkgRunning = Get-NetTCPConnection -LocalAddress '127.0.0.1' -LocalPort 16180 -State Listen -ErrorAction SilentlyContinue
if (-not $bkgRunning) {
    Start-Process -FilePath $python -ArgumentList @(('"' + $bkgScript + '"')) -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logs 'bkg-local-stdout.log') -RedirectStandardError (Join-Path $logs 'bkg-local-stderr.log') | Out-Null
}

. (Join-Path $PSScriptRoot 'file_hash.ps1')
$manifest = Get-Content -Raw -LiteralPath (Join-Path $ClientRoot 'LoveRitmo.lab-patch.json') | ConvertFrom-Json
if ((Get-LabFileSha256 -LiteralPath $labExe) -ne $manifest.patched_sha256) { throw 'El ejecutable no coincide con su manifiesto de parche.' }
$process = Start-Process -FilePath $labExe -WorkingDirectory $ClientRoot -PassThru
& (Join-Path $PSScriptRoot 'start_diagnostics.ps1') -ClientProcessId $process.Id -ClientRoot $ClientRoot
& $python (Join-Path $PSScriptRoot 'display_adapter.py') --pid $process.Id --client-root $ClientRoot
[PSCustomObject]@{ProcessId=$process.Id;Server="${ServerIp}:$LoginPort";Scope='Servidor privado remoto'} | ConvertTo-Json
