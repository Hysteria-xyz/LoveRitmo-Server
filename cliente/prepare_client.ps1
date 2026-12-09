param(
    [string]$GameRoot = ((Get-Content -LiteralPath (Join-Path (Split-Path -Parent $PSScriptRoot) 'local_settings.json') -Raw | ConvertFrom-Json).game_root),
    [string]$Destination = (Join-Path (Split-Path -Parent $PSScriptRoot) 'client')
)
$ErrorActionPreference = 'Stop'
$source = (Resolve-Path -LiteralPath $GameRoot).Path
$target = [System.IO.Path]::GetFullPath($Destination)
if ($target -eq $source -or (Test-Path -LiteralPath $target)) {
    throw 'Destination must be a new directory distinct from the original client.'
}
New-Item -ItemType Directory -Path $target | Out-Null
Get-ChildItem -LiteralPath $source -File | Where-Object {
    $_.Name -eq 'LoveRitmo.exe' -or $_.Extension -in @('.dll', '.ini', '.dat', '.cfg', '.crz', '.kif', '.rc') -and $_.Name -notlike 'unins*'
} | ForEach-Object {
    Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $target $_.Name)
}
foreach ($name in @('MediaPath', 'Img', 'Shader', 'Pack', 'apply', 'fetch')) {
    $resource = Join-Path $source $name
    if (Test-Path -LiteralPath $resource -PathType Container) {
        New-Item -ItemType Junction -Path (Join-Path $target $name) -Target $resource | Out-Null
    }
}
$xigncode = Join-Path $source 'XIGNCODE'
if (Test-Path -LiteralPath $xigncode) {
    $xignTarget = Join-Path $target 'XIGNCODE'
    New-Item -ItemType Directory -Path $xignTarget | Out-Null
    Get-ChildItem -LiteralPath $xigncode -File | Where-Object { $_.Extension -eq '.xem' } | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $xignTarget $_.Name)
    }
}
@'
[NETWORK]
IP=127.0.0.1
PORT=16101

[USERINFO]
SN=1
ID=portfolio
Pass=lab
Auto=0
'@ | Set-Content -LiteralPath (Join-Path $target 'NetSetup.ini') -Encoding ascii
. (Join-Path $PSScriptRoot 'file_hash.ps1')
$original = Get-LabFileSha256 -LiteralPath (Join-Path $source 'LoveRitmo.exe')
$copy = Get-LabFileSha256 -LiteralPath (Join-Path $target 'LoveRitmo.exe')
if ($original -ne $copy) {
    throw 'Client copy digest mismatch'
}
[PSCustomObject]@{Client=$target;Sha256=$copy;OriginalModified=$false} | ConvertTo-Json
