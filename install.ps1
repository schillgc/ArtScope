$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

$py = if ($env:PYTHON) { $env:PYTHON } else { 'python' }
if (-not (Get-Command $py -ErrorAction SilentlyContinue)) {
    Write-Error "Python not found as '$py'. Install Python 3.10+ and retry."
}

if (-not (Test-Path .venv)) {
    Write-Host '==> creating virtualenv'
    & $py -m venv .venv
}

$activate = Join-Path $PWD '.venv\Scripts\Activate.ps1'
. $activate

Write-Host '==> installing artscope (editable, zero required deps)'
python -m pip install --quiet --upgrade pip
python -m pip install --quiet -e .

Write-Host '==> initializing local data'
$env:ARTSCOPE_ENABLE_NETWORK = '0'
python -m artscope init
python -m artscope doctor

Write-Host @'

ArtScope is installed. Activate the venv in new shells with:

    .\.venv\Scripts\Activate.ps1

Then:

    artscope research artist --artist "Hilma af Klint" --offline
'@
