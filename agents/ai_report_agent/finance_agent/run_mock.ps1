# 프로젝트 루트 또는 finance_agent 어디서든 실행할 수 있다.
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
if (-not (Test-Path -LiteralPath $projectPython)) {
    throw 'Python 3.12 이상을 설치하고 README의 환경 준비를 실행하세요.'
}
& $projectPython (Join-Path $PSScriptRoot 'run_mock.py') @args
exit $LASTEXITCODE
