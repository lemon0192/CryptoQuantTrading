$ErrorActionPreference = "Stop"

$env:CQT_REQUIRE_STORAGE_DEPS = "1"
$env:CQT_REQUIRE_UI_DEPS = "1"
$env:QT_QPA_PLATFORM = "offscreen"

$python = if (Test-Path ".\.venv\Scripts\python.exe") { ".\.venv\Scripts\python.exe" } else { "python" }
$ruff = if (Test-Path ".\.venv\Scripts\ruff.exe") { ".\.venv\Scripts\ruff.exe" } else { "ruff" }
$cqt = if (Test-Path ".\.venv\Scripts\cqt.exe") { ".\.venv\Scripts\cqt.exe" } else { "cqt" }

Write-Host "[1/6] Compiling bytecode..."
& $python -m compileall -q src

Write-Host "[2/6] Checking dependency consistency..."
& $python -m pip check

Write-Host "[3/6] Running ruff lint..."
& $ruff check src tests

Write-Host "[4/6] Running full pytest suite..."
& $python -m pytest -q

Write-Host "[5/6] Verifying packaged QML resources & static AST invariants..."
& $python -c "from cryptoquanttrading.release import audit_codebase_invariants, verify_packaged_qml_resources; a = audit_codebase_invariants(); q = verify_packaged_qml_resources(); assert a.passed, a.findings; assert q.verified, q.missing_files; print('AST checked:', a.checked_files, 'QML checked:', len(q.checked_files))"

Write-Host "[6/6] Running CLI doctor & offscreen UI smoke..."
& $cqt version
& $cqt doctor --json
& $cqt ui --smoke

Write-Host "Windows release verification passed."
