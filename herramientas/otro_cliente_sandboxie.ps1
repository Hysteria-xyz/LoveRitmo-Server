param(
    # Cuenta con la que entra esta copia (otra distinta de la que ya esta jugando).
    [Parameter(Mandatory=$true)][string]$Usuario,
    # Servidor al que se conecta: el mismo que la primera copia (127.0.0.1 si el servidor es este PC).
    [string]$Servidor = '127.0.0.1',
    # Caja de Sandboxie: una distinta por cada copia extra (DefaultBox, Caja2, Caja3...).
    [string]$Caja = 'DefaultBox',
    [int]$LoginPort = 16101,
    [int]$CanjePort = 16103,
    [string]$Sandboxie = 'C:\Program Files\Sandboxie-Plus\Start.exe',
    # Carpeta raiz de las cajas (la de Sandboxie por defecto).
    [string]$RaizCajas = ('C:\Sandbox\' + $env:USERNAME)
)
# Abre otra copia del juego dentro de Sandboxie, para probar con varios jugadores en un solo PC.
# Antes hay que haber abierto el juego una vez con Conectar_a_Servidor.bat (o Launcher.bat si el
# servidor es este PC): esa primera copia deja preparada la carpeta client\ para ese servidor.
# La contrasena se pide sin mostrarla y no se guarda; el ticket sirve una sola vez.
$ErrorActionPreference = 'Stop'
$lab = Split-Path -Parent $PSScriptRoot
$client = Join-Path $lab 'client'
$exe = Join-Path $client 'LoveRitmo.exe'
if (-not (Test-Path -LiteralPath $exe)) { throw 'Falta client\LoveRitmo.exe: abre antes el juego una vez con Conectar_a_Servidor.bat o Launcher.bat.' }
if (-not (Test-Path -LiteralPath $Sandboxie)) { throw "No se encuentra Sandboxie en $Sandboxie (instala Sandboxie-Plus o indica -Sandboxie)." }
if ($Usuario -notmatch '^[A-Za-z0-9_]{3,16}$') { throw 'Usuario: 3 a 16 letras, numeros o guion bajo.' }
if ($Caja -notmatch '^[A-Za-z0-9_]{1,32}$') { throw 'Nombre de caja no valido.' }
$parsed = $null
if (-not [System.Net.IPAddress]::TryParse($Servidor, [ref]$parsed) -or $parsed.AddressFamily -ne 'InterNetwork') { throw 'El servidor debe ser una IPv4.' }
$python = Join-Path $lab '.venv\Scripts\python.exe'

# Ticket de un solo uso, como en cliente\start_remote.ps1.
$secure = Read-Host "Contrasena de $Usuario (no se muestra)" -AsSecureString
$pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
try { $plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer) }
finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
try {
    $body = [Text.Encoding]::UTF8.GetBytes((@{ usuario = $Usuario; clave = $plain } | ConvertTo-Json -Compress))
    $answer = Invoke-RestMethod -Method Post -Uri "http://${Servidor}:$CanjePort/entrar" -Headers @{ 'X-R2' = '1' } -Body $body -ContentType 'application/json; charset=utf-8' -TimeoutSec 20 -UseBasicParsing
} finally { $plain = $null; $body = $null }
if ([string]$answer.ticket -notmatch '^[A-Z0-9]{6,16}$') { throw 'Respuesta de la puerta de tickets inesperada.' }

# El juego lee NetSetup.ini al arrancar. Dentro de la caja lee su propia copia si existe; si no,
# la del disco. Se escriben las dos.
$ini = @"
[NETWORK]
IP=$Servidor
PORT=$LoginPort

[USERINFO]
SN=1
ID=$($answer.ticket)
Pass=
Auto=0
"@
$ini | Set-Content -LiteralPath (Join-Path $client 'NetSetup.ini') -Encoding ascii
$full = [IO.Path]::GetFullPath($client)
$inBox = Join-Path (Join-Path (Join-Path $RaizCajas $Caja) ('drive\' + $full.Substring(0, 1))) ($full.Substring(3) + '\NetSetup.ini')
if (Test-Path -LiteralPath (Split-Path -Parent $inBox)) { $ini | Set-Content -LiteralPath $inBox -Encoding ascii }

$before = @(Get-Process LoveRitmo -ErrorAction SilentlyContinue | ForEach-Object Id)
Start-Process -FilePath $Sandboxie -ArgumentList @("/box:$Caja", ('"' + $exe + '"')) -WorkingDirectory $client
$game = $null
for ($i = 0; $i -lt 60 -and -not $game; $i++) {
    Start-Sleep -Milliseconds 500
    $game = Get-Process LoveRitmo -ErrorAction SilentlyContinue | Where-Object { $before -notcontains $_.Id } | Select-Object -First 1
}
if (-not $game) { throw "La copia no arranco dentro de la caja $Caja." }
Write-Host "Copia en la caja ${Caja}: proceso $($game.Id), cuenta $Usuario."
New-Item -ItemType Directory -Path (Join-Path $lab 'evidence') -Force | Out-Null
Start-Process -FilePath $python -ArgumentList @(('"' + (Join-Path $lab 'cliente\xigncode_alert.py') + '"'), '--pid', $game.Id, '--client-root', ('"' + $client + '"'), '--log', ('"' + (Join-Path $lab "evidence\xigncode-alert-$Caja.ndjson") + '"')) -WindowStyle Hidden | Out-Null
& $python (Join-Path $lab 'cliente\display_adapter.py') --pid $game.Id --client-root $client
