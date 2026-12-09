#Requires -RunAsAdministrator
# Abre en el Firewall de Windows SOLO los puertos del login server, del game server y de la puerta de tickets.
# El puerto de musica (16180) nunca se abre. Ejecutar como administrador; revisar antes.
param([string]$Config = (Join-Path (Split-Path -Parent $PSScriptRoot) 'server.json'))
$ErrorActionPreference = 'Stop'
$settings = Get-Content -LiteralPath $Config -Raw | ConvertFrom-Json
$ports = @([int]$settings.login_port, [int]$settings.game_port)
if (-not $ports[0]) { $ports = @(16101, 16102) }
# Puerta de tickets (login del lanzador, y canje de pases con Cuenta Enenos).
$ports += $(if ($settings.canje_port) { [int]$settings.canje_port } else { 16103 })
foreach ($port in $ports) {
    $name = "LoveRitmo servidor privado TCP $port"
    if (-not (Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue)) {
        New-NetFirewallRule -DisplayName $name -Direction Inbound -Protocol TCP -LocalPort $port -Action Allow -Profile Any | Out-Null
    }
    Write-Output "Regla activa: $name"
}
Write-Output 'Para quitarlas: Get-NetFirewallRule -DisplayName "LoveRitmo servidor privado*" | Remove-NetFirewallRule'
