# Runs the automated tests. Parts:
#   unit    : Python logic and Kotlin model tests, on this PC only
#   screens : app screens on the emulator, switches nothing
#   sim     : every run outcome with simulated plugs
#   cameras : camera list and checks (pretend cameras, then a look-only real search)
#   flow    : add, run and remove SPARE test plugs by tapping through the app
#   real    : real reboots of the SPARE test plugs only
#   daily   : the daily trigger
# Example:  .\run_tests.ps1 unit sim      (no arguments = everything)
param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Parts)
if (-not $Parts) { $Parts = 'unit', 'screens', 'sim', 'cameras', 'flow', 'real', 'daily' }
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONUNBUFFERED = '1'
$failed = @()

foreach ($part in $Parts) {
    Write-Output "===== $part ====="
    switch ($part) {
        'unit' {
            # Needs python-kasa 0.12.0 for this PC:  python -m pip install --target k python-kasa==0.12.0
            $env:PYTHONPATH = 'k'
            cmd /c "python -m unittest discover -s tests 2>&1"
            if ($LASTEXITCODE) { $failed += 'unit (python)' }
            $env:PYTHONPATH = ''
            .\gradlew.bat testDebugUnitTest --console=plain --warning-mode=none
            if ($LASTEXITCODE) { $failed += 'unit (kotlin)' }
        }
        'screens' { python tests\device\test_screens.py; if ($LASTEXITCODE) { $failed += $part } }
        'sim' { python tests\device\test_runs_simulated.py; if ($LASTEXITCODE) { $failed += $part } }
        'cameras' { python tests\device\test_cameras.py; if ($LASTEXITCODE) { $failed += $part } }
        'flow' { python tests\device\test_flow_real.py; if ($LASTEXITCODE) { $failed += $part } }
        'real' { python tests\device\test_runs_real.py; if ($LASTEXITCODE) { $failed += $part } }
        'daily' { python tests\device\test_daily.py; if ($LASTEXITCODE) { $failed += $part } }
        default { Write-Output "unknown part: $part"; $failed += $part }
    }
}
if ($failed) { Write-Output "FAILED: $($failed -join ', ')"; exit 1 }
Write-Output 'ALL REQUESTED TESTS PASSED'
