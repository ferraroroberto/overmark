#Requires -Version 5.1
<#
.SYNOPSIS
    Pre-ship verification gate. One pass/fail pipeline, fail-fast.

.DESCRIPTION
    Stages: byte-compile (src, tests), ruff lint, run_ratchets.py (every enabled ratchet,
    then the unit tests, recorded in the machine-local unit ledger, inside the runtime
    write probe), the test value ratchet over that run, then the browser suite (tests/e2e)
    inside its own runtime write probe. Run from the repo root with the repo's own .venv;
    nothing is activated.
#>
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$py = Join-Path (Get-Location) '.venv/Scripts/python.exe'
if (-not (Test-Path $py)) { Write-Error "No .venv: run 'py -m venv .venv' then pip install -r requirements-dev.txt"; exit 1 }

function Invoke-Stage([string]$Name, [scriptblock]$Body) {
    Write-Host "== $Name"
    & $Body
    if ($LASTEXITCODE -ne 0) { Write-Host "GATE-RESULT: FAIL ($Name)"; exit 1 }
}

Invoke-Stage 'byte-compile' { & $py -m compileall -q src tests }
Invoke-Stage 'ruff' { & $py -m ruff check . }
# The ledger is this machine's history, shared by every worktree, so it sits outside the tree.
$tvState = & $py -c "from src.runtime_data import runtime_data_dir; print(runtime_data_dir('overmark') / 'test-value')"
if ($LASTEXITCODE -ne 0 -or -not $tvState) { Write-Host 'GATE-RESULT: FAIL (test value state folder)'; exit 1 }
$tvLedger = Join-Path $tvState 'gate-unit-ledger.jsonl'
$tvRun = [guid]::NewGuid().ToString('N')
# Exit 3 from a ratchet means not confirmed; the runner reports it and fails, never passes.
Invoke-Stage 'ratchets and unit tests' {
    & $py -m fleet_ratchets.run_ratchets --tests $py scripts/unit_ledger.py run --ledger $tvLedger --label gate --run-id $tvRun $py -m pytest -q -p scripts.unit_ledger_pytest --ignore=tests/e2e
    if ($LASTEXITCODE -ne 0) {
        # The ledger wrapper hands its child no std handles, so a red run above shows no test
        # output (ferraroroberto/project-scaffolding#1509): repeat it unwrapped, keep the red.
        $code = $LASTEXITCODE
        & $py -m pytest -q --ignore=tests/e2e
        $global:LASTEXITCODE = $code
    }
}
Invoke-Stage 'test value ratchet' {
    & $py -m fleet_ratchets.test_value_ratchet --rules new-test-value --ledger $tvLedger --run-id $tvRun --coverage-map (Join-Path $tvState 'test-value-coverage-map.json') --probe-dir scripts/spawn_probe
}
# The browser suite stays out of the ledger, so it runs apart, inside its own runtime write probe.
$snapshot = Join-Path ([IO.Path]::GetTempPath()) "runtime-write-snapshot-e2e-$PID.json"
Invoke-Stage 'runtime write snapshot (e2e)' { & $py -m fleet_ratchets.runtime_write_ratchet --snapshot $snapshot }
Invoke-Stage 'e2e' { & $py -m pytest -q tests/e2e }
Invoke-Stage 'runtime write probe (e2e)' { & $py -m fleet_ratchets.runtime_write_ratchet --probe $snapshot }
Remove-Item -Force -ErrorAction SilentlyContinue $snapshot
Write-Host 'GATE-RESULT: PASS'
