$ErrorActionPreference = 'Stop'
$projectPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $projectPython)) {
    $bundledPython = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
    if ((Test-Path -LiteralPath (Join-Path $PSScriptRoot '.deps')) -and (Test-Path -LiteralPath $bundledPython)) {
        $projectPython = $bundledPython
    } else {
        $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
        if ($pythonCommand) { $projectPython = $pythonCommand.Source }
    }
}
if (-not (Test-Path -LiteralPath $projectPython)) { throw 'Python 3.12 이상이 필요합니다.' }
& $projectPython (Join-Path $PSScriptRoot 'run_live.py') @args
exit $LASTEXITCODE
