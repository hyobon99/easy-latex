$ErrorActionPreference = 'Stop'
$entry = Join-Path (Split-Path -Parent $PSScriptRoot) 'tools\build.py'
$env:PYTHONUTF8 = '1'
$env:PYTHONNOUSERSITE = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
if ($env:RS_PYTHON) {
    & $env:RS_PYTHON -B $entry @args
    exit $LASTEXITCODE
}
if (Get-Command py.exe -ErrorAction SilentlyContinue) {
    foreach ($ver in @('-3.14','-3.13')) {
        try {
            $ErrorActionPreference = 'Continue'
            & py.exe $ver -c 'import sys' 2>$null
            $found = $LASTEXITCODE -eq 0
        } finally {
            $ErrorActionPreference = 'Stop'
        }
        if ($found) {
            & py.exe $ver -B $entry @args
            exit $LASTEXITCODE
        }
    }
}
if (Get-Command python.exe -ErrorAction SilentlyContinue) {
    & python.exe -B $entry @args
    exit $LASTEXITCODE
}
throw 'Install CPython 3.13 or 3.14 for Windows x64 or set RS_PYTHON.'
