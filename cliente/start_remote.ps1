param(
    [Parameter(Mandatory=$true)][string]$ServerIp,
    [int]$LoginPort = 16101,
    [string]$Username = '',
    [int]$CanjePort = 16103,
    # Ticket ya obtenido (pruebas automaticas): se salta la peticion de usuario y contrasena.
    [string]$Ticket = '',
    [string]$GameRoot = ((Get-Content -LiteralPath (Join-Path (Split-Path -Parent $PSScriptRoot) 'local_settings.json') -Raw | ConvertFrom-Json).game_root),
    [string]$ClientRoot = (Join-Path (Split-Path -Parent $PSScriptRoot) 'client')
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

# El cliente de laboratorio entra con login directo: solo envia el ID de NetSetup.ini, sin clave.
# Por eso primero se pide al servidor un ticket de un solo uso (valido unos minutos, solo desde
# esta IP) y se escribe como ID. Con Cuenta Enenos el ticket sale del pase firmado del portero.
function Invoke-LabJson([string]$Method, [string]$Uri, $Body, [string]$Bearer) {
    $headers = @{ 'X-R2' = '1' }
    if ($Bearer) { $headers['Authorization'] = "Bearer $Bearer" }
    $arguments = @{ Method = $Method; Uri = $Uri; Headers = $headers; TimeoutSec = 20; UseBasicParsing = $true }
    if ($null -ne $Body) {
        $arguments['Body'] = [Text.Encoding]::UTF8.GetBytes(($Body | ConvertTo-Json -Compress))
        $arguments['ContentType'] = 'application/json; charset=utf-8'
    }
    try { return Invoke-RestMethod @arguments }
    catch {
        $detail = $_.ErrorDetails.Message
        try { $parsedError = $detail | ConvertFrom-Json } catch { $parsedError = $null }
        if ($parsedError -and $parsedError.texto) { throw $parsedError.texto }
        if ($parsedError -and $parsedError.error) { throw "Rechazado: $($parsedError.error)" }
        throw
    }
}
function Read-LabSecret([string]$Prompt) {
    $secure = Read-Host $Prompt -AsSecureString
    $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
}
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$ticketBase = "http://${ServerIp}:$CanjePort"
if ($Ticket) {
    $redeemed = [PSCustomObject]@{ usuario = $Username; ticket = $Ticket }
} else {
try { $info = Invoke-LabJson GET "$ticketBase/info" $null $null }
catch { throw "No responde la puerta de tickets del servidor ($ticketBase). Revisa la IP y que el puerto $CanjePort este abierto." }
if ($info.auth -eq 'enenos') {
    $portero = [string]$info.portero
    if ($portero -notmatch '^https://[^/\s]+') { throw 'El servidor no indica un portero https valido.' }
    Write-Host ("Cuenta Enenos en " + ([Uri]$portero).Host + " (juego: " + $info.juego + ")")
    $enenosUser = Read-Host 'Usuario de Cuenta Enenos'
    $plain = Read-LabSecret 'Clave de Cuenta Enenos (no se muestra)'
    $sha = [Security.Cryptography.SHA256]::Create()
    $hash = -join ($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($plain)) | ForEach-Object { $_.ToString('X2') })
    $plain = $null
    $session = Invoke-LabJson POST "$($portero.TrimEnd('/'))/entrar" @{ usuario = $enenosUser; pass_sha256_upper = $hash } $null
    $hash = $null
    try {
        $pass = Invoke-LabJson POST "$($portero.TrimEnd('/'))/pase" @{ juego = [string]$info.juego } $session.sesion
    } finally {
        # La sesion del portero no se guarda: se cierra en cuanto se tiene el pase.
        try { Invoke-LabJson POST "$($portero.TrimEnd('/'))/salir" @{} $session.sesion | Out-Null } catch { }
    }
    $redeemed = Invoke-LabJson POST "$ticketBase/canje" @{ pase = [string]$pass.pase } $null
} else {
    if (-not $Username) { $Username = Read-Host 'Tu usuario' }
    if ($Username -notmatch '^[A-Za-z0-9_]{3,16}$') { throw 'Usuario: 3 a 16 letras, numeros o guion bajo.' }
    $plain = Read-LabSecret 'Tu contrasena (no se muestra)'
    try { $redeemed = Invoke-LabJson POST "$ticketBase/entrar" @{ usuario = $Username; clave = $plain } $null }
    finally { $plain = $null }
}
}
$Username = [string]$redeemed.usuario
$ticket = [string]$redeemed.ticket
if ($ticket -notmatch '^[A-Z0-9]{6,16}$') { throw 'Respuesta de la puerta de tickets inesperada.' }
Write-Host "Entrando como $Username."

# NetSetup.ini de la copia: direccion del servidor y el ticket como ID (sirve una sola vez).
@"
[NETWORK]
IP=$ServerIp
PORT=$LoginPort

[USERINFO]
SN=1
ID=$ticket
Pass=
Auto=0
"@ | Set-Content -LiteralPath (Join-Path $ClientRoot 'NetSetup.ini') -Encoding ascii

$logs = Join-Path (Split-Path -Parent $PSScriptRoot) 'evidence'
New-Item -ItemType Directory -Path $logs -Force | Out-Null
$bkgScript = Join-Path (Split-Path -Parent $PSScriptRoot) 'servidor\login\bkg_http.py'
$bkgRunning = Get-NetTCPConnection -LocalAddress '127.0.0.1' -LocalPort 16180 -State Listen -ErrorAction SilentlyContinue
if (-not $bkgRunning) {
    Start-Process -FilePath $python -ArgumentList @(('"' + $bkgScript + '"')) -WorkingDirectory (Split-Path -Parent $PSScriptRoot) -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logs 'bkg-local-stdout.log') -RedirectStandardError (Join-Path $logs 'bkg-local-stderr.log') | Out-Null
}

. (Join-Path $PSScriptRoot 'file_hash.ps1')
$manifest = Get-Content -Raw -LiteralPath (Join-Path $ClientRoot 'LoveRitmo.lab-patch.json') | ConvertFrom-Json
if ((Get-LabFileSha256 -LiteralPath $labExe) -ne $manifest.patched_sha256) { throw 'El ejecutable no coincide con su manifiesto de parche.' }
$process = Start-Process -FilePath $labExe -WorkingDirectory $ClientRoot -PassThru
# XIGNCODE ya no puede actualizarse (sus servidores cerraron) y muestra una alerta: se acepta sola.
Start-Process -FilePath $python -ArgumentList @(('"' + (Join-Path $PSScriptRoot 'xigncode_alert.py') + '"'), '--pid', $process.Id, '--client-root', ('"' + $ClientRoot + '"'), '--log', ('"' + (Join-Path (Split-Path -Parent $PSScriptRoot) 'evidence\xigncode-alert.ndjson') + '"')) -WindowStyle Hidden | Out-Null
& (Join-Path $PSScriptRoot 'start_diagnostics.ps1') -ClientProcessId $process.Id -ClientRoot $ClientRoot
& $python (Join-Path $PSScriptRoot 'display_adapter.py') --pid $process.Id --client-root $ClientRoot
[PSCustomObject]@{ProcessId=$process.Id;Server="${ServerIp}:$LoginPort";Scope='Servidor privado remoto'} | ConvertTo-Json
