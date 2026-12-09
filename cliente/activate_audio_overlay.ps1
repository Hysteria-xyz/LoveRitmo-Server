param(
    [string]$GameRoot = ((Get-Content -LiteralPath (Join-Path (Split-Path -Parent $PSScriptRoot) 'local_settings.json') -Raw | ConvertFrom-Json).game_root),
    [string]$ClientRoot = (Join-Path (Split-Path -Parent $PSScriptRoot) 'client')
)
$ErrorActionPreference = 'Stop'
$clientPath = [IO.Path]::GetFullPath($ClientRoot).TrimEnd('\')
$gamePath = [IO.Path]::GetFullPath($GameRoot).TrimEnd('\')
if ($clientPath -eq $gamePath) { throw 'La copia de laboratorio debe ser distinta del cliente original.' }
$catalogPath = Join-Path (Split-Path -Parent $PSScriptRoot) 'data\music-catalog.json'
$catalog = Get-Content -LiteralPath $catalogPath -Raw | ConvertFrom-Json
$overlay = [IO.Path]::GetFullPath($catalog.media_root)
foreach ($resource in 'Sound\BKG','PARAM\soundhashtable.slk.spak') {
    if (-not (Test-Path -LiteralPath (Join-Path $overlay $resource))) { throw "Overlay musical incompleto: $resource" }
}
$mediaPath = Join-Path $clientPath 'MediaPath'
$mediaItem = Get-Item -LiteralPath $mediaPath -Force
if ($mediaItem.LinkType -ne 'Junction') { throw 'MediaPath del laboratorio debe ser una junction; no se reemplazara una carpeta real.' }
$currentTarget = [IO.Path]::GetFullPath([string]$mediaItem.Target)
if ($currentTarget.TrimEnd('\') -eq $overlay.TrimEnd('\')) { return }
$originalMedia = Join-Path $gamePath 'MediaPath'
if ($currentTarget.TrimEnd('\') -ne $originalMedia.TrimEnd('\')) { throw 'MediaPath apunta a otra copia; no se modificara ese enlace.' }
$backupPath = Join-Path $clientPath 'MediaPath.original-link'
if ((Split-Path -Parent $mediaPath) -ne $clientPath -or (Split-Path -Parent $backupPath) -ne $clientPath) { throw 'Ruta de enlace fuera del cliente de laboratorio.' }
if (Test-Path -LiteralPath $backupPath) { throw 'Ya existe el enlace de respaldo; no se sobrescribira.' }
$labExe = Join-Path $clientPath 'LoveRitmo.exe'
Get-CimInstance Win32_Process -Filter "Name = 'LoveRitmo.exe'" | Where-Object { $_.ExecutablePath -eq $labExe } | ForEach-Object { Stop-Process -Id $_.ProcessId }
# Move only the verified junction inside the laboratory directory, never its target.
Move-Item -LiteralPath $mediaPath -Destination $backupPath
try {
    New-Item -ItemType Junction -Path $mediaPath -Target $overlay | Out-Null
} catch {
    Move-Item -LiteralPath $backupPath -Destination $mediaPath
    throw
}
Write-Output 'Recursos musicales recuperados activados en la copia de laboratorio.'
