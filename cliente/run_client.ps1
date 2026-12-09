param([string]$ClientRoot = (Join-Path (Split-Path -Parent $PSScriptRoot) 'client'))
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'file_hash.ps1')
$executable = Join-Path $ClientRoot 'LoveRitmo.exe'
if (-not (Test-Path -LiteralPath $executable)) {
    throw 'Prepare the laboratory copy with prepare_client.ps1 first.'
}
$listener = Get-NetTCPConnection -LocalAddress '127.0.0.1' -LocalPort 16101 -State Listen -ErrorAction SilentlyContinue
if (-not $listener) {
    throw 'Start servidor\main.py on 127.0.0.1:16101 first.'
}
$manifestPath = Join-Path $ClientRoot 'LoveRitmo.lab-patch.json'
if (-not (Test-Path -LiteralPath $manifestPath)) {
    throw 'Apply apply_lab_patch.py before starting the client.'
}
$manifest = Get-Content -Raw -LiteralPath $manifestPath | ConvertFrom-Json
if ((Get-LabFileSha256 -LiteralPath $executable) -ne $manifest.patched_sha256) {
    throw 'Laboratory executable digest does not match its patch manifest.'
}
$process = Start-Process -FilePath $executable -WorkingDirectory $ClientRoot -PassThru
# XIGNCODE ya no puede actualizarse (sus servidores cerraron) y muestra una alerta: se acepta sola.
Start-Process -FilePath (Get-Command python.exe -ErrorAction Stop).Source -ArgumentList @(('"' + (Join-Path $PSScriptRoot 'xigncode_alert.py') + '"'), '--pid', $process.Id, '--client-root', ('"' + $ClientRoot + '"'), '--log', ('"' + (Join-Path (Split-Path -Parent $PSScriptRoot) 'evidence\xigncode-alert.ndjson') + '"')) -WindowStyle Hidden | Out-Null
& (Join-Path $PSScriptRoot 'start_diagnostics.ps1') -ClientProcessId $process.Id -ClientRoot $ClientRoot
$displayPython = (Get-Command python.exe -ErrorAction Stop).Source
& $displayPython (Join-Path $PSScriptRoot 'display_adapter.py') --pid $process.Id --client-root $ClientRoot
if ($LASTEXITCODE -ne 0) { throw 'No se pudo aplicar la resolución. Revisa el registro del lanzador.' }
[PSCustomObject]@{ProcessId=$process.Id;Client=$executable;Server='127.0.0.1:16101';Scope='Local laboratory'} | ConvertTo-Json
