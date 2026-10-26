$ErrorActionPreference = 'Stop'
$projectPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $projectPython)) {
    $bundledPython = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
    if ((Test-Path -LiteralPath (Join-Path $PSScriptRoot '.deps')) -and (Test-Path -LiteralPath $bundledPython)) {
        $projectPython = $bundledPython
    } else {
        $projectPython = (Get-Command python -ErrorAction Stop).Source
    }
}
& $projectPython (Join-Path $PSScriptRoot 'run_service.py') @args
exit $LASTEXITCODE
