$ErrorActionPreference = "Stop"

$env:CQT_REQUIRE_STORAGE_DEPS = "1"

$python = if (Test-Path ".\.venv\Scripts\python.exe") { ".\.venv\Scripts\python.exe" } else { "python" }
$ruff = if (Test-Path ".\.venv\Scripts\ruff.exe") { ".\.venv\Scripts\ruff.exe" } else { "ruff" }
$cqt = if (Test-Path ".\.venv\Scripts\cqt.exe") { ".\.venv\Scripts\cqt.exe" } else { "cqt" }

Write-Host "[1/7] Building and testing web frontend..."
Push-Location web
try {
    npm ci
    npm test
    npm run build
} finally {
    Pop-Location
}

Write-Host "[2/7] Compiling bytecode..."
& $python -m compileall -q src

Write-Host "[3/7] Checking dependency consistency..."
& $python -m pip check

Write-Host "[4/7] Running ruff lint..."
& $ruff check src tests

Write-Host "[5/7] Running full pytest suite..."
& $python -m pytest -q

Write-Host "[6/7] Verifying packaged web resources & static AST invariants..."
& $python -c "from cryptoquanttrading.release import audit_codebase_invariants, verify_packaged_web_resources; a = audit_codebase_invariants(); w = verify_packaged_web_resources(); assert a.passed, a.findings; assert w.verified, w.missing_files; print('AST checked:', a.checked_files, 'Web static checked:', len(w.checked_files))"

Write-Host "[7/7] Running CLI doctor & web UI smoke..."
& $cqt version
& $cqt doctor --json
& $cqt ui --smoke

Write-Host "Windows release verification passed."
