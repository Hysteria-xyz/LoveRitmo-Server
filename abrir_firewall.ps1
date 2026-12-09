#Requires -RunAsAdministrator
# Abre en el Firewall de Windows SOLO los puertos del login server y del game server.
# El puerto de musica (16180) nunca se abre. Ejecutar como administrador; revisar antes.
param([string]$Config = (Join-Path $PSScriptRoot 'server.json'))
$ErrorActionPreference = 'Stop'
$settings = Get-Content -LiteralPath $Config -Raw | ConvertFrom-Json
$ports = @([int]$settings.login_port, [int]$settings.game_port)
if (-not $ports[0]) { $ports = @(16101, 16102) }
foreach ($port in $ports) {
    $name = "LoveRitmo servidor privado TCP $port"
    if (-not (Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue)) {
        New-NetFirewallRule -DisplayName $name -Direction Inbound -Protocol TCP -LocalPort $port -Action Allow -Profile Any | Out-Null
    }
    Write-Output "Regla activa: $name"
}
Write-Output 'Para quitarlas: Get-NetFirewallRule -DisplayName "LoveRitmo servidor privado*" | Remove-NetFirewallRule'
