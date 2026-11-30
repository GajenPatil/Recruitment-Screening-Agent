$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $python = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
    $testDirectory = ".test-tmp/evaluation-$([guid]::NewGuid())"
    & $python -m pytest -q --tb=short --cov-report= -p no:cacheprovider "--basetemp=$testDirectory"
    $backendExit = $LASTEXITCODE
    Push-Location frontend
    try {
        & npm.cmd test
        $frontendExit = $LASTEXITCODE
    } finally {
        Pop-Location
    }
    if ($backendExit -ne 0 -or $frontendExit -ne 0) { exit 1 }
} finally {
    Pop-Location
}
