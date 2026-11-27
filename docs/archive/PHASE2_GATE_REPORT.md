# Phase 2 Gate Report — P2-G1 (CI · 의존성 · 통합 테스트 게이트 정비)

> **기준 날짜:** 2026-11-13  
> **기준 커밋 (`main`):** `cee0f28` (`v0.2.0` — Phase 1–2 Bybit ingestion & Parquet snapshots)  
> **작업 브랜치:** `chore/p2-g1-ci-storage-verification`  
> **패치 범위:** `P2-G1` (CI 워크플로, 개발/저장소 의존성 확인, Ruff 정적 검사 해소, `tests/test_snapshot.py` skip=0 게이트 및 회귀 테스트 보강)

---

## 1. 감사 요약 및 변경 전후 차이

### 변경 전 (`main` @ `cee0f28`) 상태

1. **로컬 환경:** 작업 PC에는 `Python 3.14.10`(`py` 런처)만 설치되어 있고 가상환경(`.venv`) 및 `pyarrow`/`duckdb`/`pytest`/`ruff` 패키지가 미설치 상태였음 (`python` 기본 명령은 Windows Store 스텁으로 연결됨).
2. **의존성 설치 후 초기 실행 결과:**
   - `pytest -q`: `78 passed` (`tests/test_snapshot.py` 3건 포함 실행, 0 skipped).
   - `ruff check .`: **24건의 Lint 오류로 실패** (`UP017` 9건, `UP035` 1건, `UP041` 1건, `UP042` 3건, `B905` 1건, `I001` 9건). 즉, `main` 기준 원격 CI의 Ruff 단계는 통과할 수 없는 상태였음.
3. **CI / 게이트 취약점:**
   - `CQT_REQUIRE_STORAGE_DEPS=1`이 설정되어 있어도 다른 경로에서 테스트가 `skip`될 경우 `pytest -q`가 종료코드 `0`을 반환할 여지가 있었음.
   - `cqt snapshots`/`cqt query-snapshot` CLI ↔ DuckDB/Parquet 연동 및 `doctor --json`의 `pyarrow_available`/`duckdb_available` 반환값에 대한 직접 회귀 테스트가 없었음.

### 변경 후 (`chore/p2-g1-ci-storage-verification`) 내역

시장 데이터 시간 의미, 스냅샷 ID/Parquet 스키마, 실거래 비활성(`live_trading_enabled: false`) 계약은 변경하지 않았습니다.

| 파일 | 변경 내용 |
|---|---|
| `.github/workflows/ci.yml` | `workflow_dispatch` 트리거 추가, `python -m pip check` 의존성 일관성 검사 단계 추가 |
| `pyproject.toml` | `[tool.ruff]`에 `src = ["src", "tests"]` 추가하여 `tests/` 내 헬퍼 모듈(`phase12_helpers`, `test_cli`)을 first-party로 정렬 |
| `src/cryptoquanttrading/adapters/exchanges/bybit.py` | `datetime.UTC` 적용(`UP017`), 중복 `socket.timeout` 및 미사용 `socket` import 제거(`UP041`) |
| `src/cryptoquanttrading/cli.py` | `datetime.UTC` 적용(`UP017`) |
| `src/cryptoquanttrading/config.py` | `collections.abc.Mapping` import 경로 정리(`UP035`) |
| `src/cryptoquanttrading/domain/models.py` | `Exchange`, `MarketKind`, `Timeframe`을 `enum.StrEnum`으로 전환(`UP042`) |
| `src/cryptoquanttrading/logging_config.py` | `datetime.UTC` 적용(`UP017`) |
| `src/cryptoquanttrading/storage/catalog.py` | `datetime.UTC` 적용(`UP017`) |
| `src/cryptoquanttrading/storage/snapshots.py` | `datetime.UTC` 적용(`UP017`), DuckDB row dict 구성 시 `zip(..., strict=True)` 적용(`B905`) |
| `tests/phase12_helpers.py`, `tests/test_*.py` | `datetime.UTC` 및 import 정렬(`I001`) 정리 |
| `tests/conftest.py` | `CQT_REQUIRE_STORAGE_DEPS=1`일 때 skipped 테스트가 1건이라도 있으면 세션을 실패(`TESTS_FAILED`) 처리하는 게이트 훅 추가 |
| `tests/test_snapshot.py` | `test_doctor_reports_storage_dependencies_available` 및 `test_cli_snapshots_and_query_snapshot_roundtrip`(생성·조회·변조 탐지) 회귀 테스트 2건 추가 |

---

## 2. 로컬 검증 환경 및 패키지 버전

- **OS:** Windows (`win32`)
- **Python:** `3.14.10` (`F:\QuantTrading\.venv\Scripts\python.exe`)
- **설치 명령:** `py -m venv .venv && .\.venv\Scripts\python.exe -m pip install -e ".[dev]"`
- **설치된 주요 패키지 버전 (`pip list`):**
  - `cryptoquanttrading==0.2.0` (editable, `F:\QuantTrading`)
  - `pyarrow==23.0.1`
  - `duckdb==1.5.6`
  - `pytest==9.2.0`
  - `ruff==0.17.5`
  - `colorama==0.4.6`, `iniconfig==2.3.1`, `packaging==26.3`, `pluggy==1.7.0`, `Pygments==2.21.0`

---

## 3. 실행 명령 및 검증 결과 (최종 수정 후)

| 검사 항목 | 실행 명령 | 결과 | 비고 |
|---|---|---|---|
| 의존성 정합성 | `.\.venv\Scripts\python.exe -m pip check` | 통과 (exit 0) | `No broken requirements found.` |
| 바이트코드 컴파일 | `.\.venv\Scripts\python.exe -m compileall -q src` | 통과 (exit 0) | 오류 없음 |
| 전체 테스트 (엄격 모드) | `$env:CQT_REQUIRE_STORAGE_DEPS="1"; .\.venv\Scripts\python.exe -m pytest -v` | 통과 (exit 0) | **80 passed, 0 failed, 0 skipped** (`test_snapshot.py` 5건 전부 실행) |
| 전체 테스트 (기본 모드) | `.\.venv\Scripts\python.exe -m pytest -q` | 통과 (exit 0) | **80 passed, 0 skipped** |
| Skip 차단 훅 단위 검증 | 임시 테스트 파일로 `pytest.skip` 실행 | 통과 | `CQT_REQUIRE_STORAGE_DEPS=1` 시 `exit=1` 및 오류 배너 출력, 미설정 시 `exit=0` |
| 정적 검사 (py312 타깃) | `.\.venv\Scripts\python.exe -m ruff check .` | 통과 (exit 0) | `All checks passed!` |
| 정적 검사 (py313 타깃) | `.\.venv\Scripts\python.exe -m ruff check --target-version py313 .` | 통과 (exit 0) | `All checks passed!` |
| CLI 헬스체크 (`-m` / `cqt`) | `.\.venv\Scripts\python.exe -m cryptoquanttrading doctor --json` / `.\.venv\Scripts\cqt.exe doctor --json` | 통과 (exit 0) | `pyarrow_available: true`, `duckdb_available: true`, `live_trading_enabled: false` |

### `doctor --json` 출력 요약

```json
{
  "application": "CryptoQuantTrading",
  "version": "0.2.0",
  "python": "3.14.10",
  "python_supported": true,
  "data_dir": "C:\\Users\\kimji\\AppData\\Local\\CryptoQuantTrading",
  "log_dir": "C:\\Users\\kimji\\AppData\\Local\\CryptoQuantTrading\\logs",
  "log_level": "INFO",
  "json_logs": false,
  "phase": 2,
  "pyarrow_available": true,
  "duckdb_available": true,
  "live_trading_enabled": false
}
```

---

## 3-A. GitHub Actions 원격 CI 검증 결과 (PR #1)

- **기준 `main` (`cee0f28`) 실행 (`43378295273`):** 4개 매트릭스 전부 `Ruff` 단계에서 실패 (`exit code 1`) — 본 패치 수정으로 해소 확인.
- **PR #1 (`chore/p2-g1-ci-storage-verification`, `6e0f724`) 실행 (`43386807314`):** **4개 환경 전부 통과 (성공)**

| 매트릭스 작업 | Python 버전 | 주요 의존성 버전 | 테스트 (`CQT_REQUIRE_STORAGE_DEPS=1`) | Ruff / `pip check` / `compileall` / `doctor` |
|---|---|---|---|---|
| `Python 3.12 / ubuntu-latest` | `3.12.16` | `pyarrow 23.0.1`, `duckdb 1.5.6` | `80 passed in 1.45s` (skip 0) | 모두 통과 (`pyarrow_available: true`, `duckdb_available: true`) |
| `Python 3.13 / ubuntu-latest` | `3.13.18` | `pyarrow 23.0.1`, `duckdb 1.5.6` | `80 passed in 1.70s` (skip 0) | 모두 통과 (`pyarrow_available: true`, `duckdb_available: true`) |
| `Python 3.12 / windows-latest` | `3.12.10` | `pyarrow 23.0.1`, `duckdb 1.5.6` | `80 passed in 24.81s` (skip 0) | 모두 통과 (`pyarrow_available: true`, `duckdb_available: true`) |
| `Python 3.13 / windows-latest` | `3.13.17` | `pyarrow 23.0.1`, `duckdb 1.5.6` | `80 passed in 3.34s` (skip 0) | 모두 통과 (`pyarrow_available: true`, `duckdb_available: true`) |

---

## 4. 미검증 항목 및 잔여 위험

1. **GitHub Actions 4개 매트릭스 상태:** **검증 완료** (`PR #1` Run `43386807314` 전 환경 통과, 문서 업데이트 커밋 후 재실행도 추가 확인).
2. **Bybit 실연동 및 스냅샷 실데이터 검증 (`P2-G2` ~ `P2-G5`):** **미검증 (후속 패치 범위)**
   - P2-G1 범위 외이며, P2-G1 PR #1 병합 승인 후 `P2-G2`에서 진행 예정.
3. **`setuptools` license 표기 경고:**
   - editable 설치 시 `pyproject.toml`의 `project.license = { text = ... }` 테이블 문법에 대해 deprecation warning(`2027-Feb-18` 기한)이 발생함. 구버전 `setuptools>=68` 호환을 위해 현 패치에서는 유지하였으며 추후 빌드 백엔드 최소 버전 상향 시 정리 가능.
4. **Windows 로컬 `python` PATH 스텁:**
   - Windows 환경에서 `python`이 Microsoft Store 스텁으로 연결되어 있는 경우 `py` 또는 `.venv\Scripts\python.exe`를 명시적으로 사용해야 함.

---

## 5. `P2-G2` ~ `P2-G5` 후속 게이트 완료 요약 (`phase2/p2-gate-verification`)

> **최종 기준 버전:** `0.2.1` (`P2-G5` 마감)

| 패치 | 커밋 | 주요 변경 및 검증 내역 | 누적 테스트 |
|---|---|---|---|
| `P2-G1` | `6f36859` (`main` 병합) | Ruff 24건 해소, CI `workflow_dispatch`/`pip check`, `skip=0` 게이트, 회귀 2건 추가, GitHub Actions 4개 매트릭스 통과 | `80 passed` (`0 skipped`) |
| `P2-G2` | `c3ab7ff` | Bybit V5 공개 현물 API 실데이터 스모크 검증(단일/반복 멱등성/다중 윈도우 >1000봉/부분 구간 이어받기/`BTCUSDT`·`ETHUSDT` 다중 타임프레임), `bybit.py` HTTP `403`/`451` 즉시 실패 및 `HTTPException`/`SSLError` 재시도 보강, 단위/통합 테스트 6건 추가 | `86 passed` (`0 skipped`) |
| `P2-G3` | `0c0578a` | 실데이터 Bybit Parquet 스냅샷 SHA256·DuckDB 대조 및 오프라인(`HTTP_PROXY`/`HTTPS_PROXY` 차단) `quality`/`query-snapshot` 검증, 크래시 복구/충돌 거부/경로·limit 검증/오프라인 테스트 4건 추가 | `90 passed` (`0 skipped`) |
| `P2-G4` | `67c2d28` | `AvailabilityMode` (`theoretical_reconstruction` / `strict_observed`), `effective_available_at`, `is_candle_available`, `filter_available_candles`, `SQLiteCatalog.list_raw_pages`, 정수 `_EPOCH` 밀리초 변환, `_parse_candle` `observed_at` UTC 검증, [ADR-0003](./decisions/0003-time-semantics-and-availability-modes.md) 및 [DATA_CONTRACT.md](./DATA_CONTRACT.md) 8절 반영, 테스트 8건 추가 | `98 passed` (`0 skipped`) |
| `P2-G5` | `phase2/p2-gate-verification` 마감 커밋 | 버전 `0.2.1` 갱신(`pyproject.toml`, `__init__.py`, `tests/test_cli.py`), [PHASE2_ACCEPTANCE.md](./PHASE2_ACCEPTANCE.md), [RELEASE_NOTES_v0.2.1.md](./RELEASE_NOTES_v0.2.1.md), [ROADMAP.md](./ROADMAP.md) 및 본 보고서 정리 | `98 passed` (`0 skipped`) |

### 5-1. `P2-G5` 로컬 최종 검증 결과 (`v0.2.1`)

- `.\.venv\Scripts\python.exe -m pip install -e ".[dev]"`: `cryptoquanttrading==0.2.1` editable 설치 통과 (`exit 0`)
- `.\.venv\Scripts\python.exe -m pip check`: `No broken requirements found.` (`exit 0`)
- `.\.venv\Scripts\python.exe -m compileall -q src`: 통과 (`exit 0`)
- `$env:CQT_REQUIRE_STORAGE_DEPS="1"; .\.venv\Scripts\python.exe -m pytest -q`: **`98 passed` (`0 failed`, `0 skipped`)**
- `.\.venv\Scripts\python.exe -m ruff check .`: `All checks passed!` (`exit 0`)
- `.\.venv\Scripts\python.exe -m cryptoquanttrading doctor --json`: `version: "0.2.1"`, `pyarrow_available: true`, `duckdb_available: true`, `live_trading_enabled: false` (`exit 0`)

### 5-2. Phase 2 종료 시점 알려진 잔여 위험 및 Phase 3 전제

1. **`setuptools` license 표기 경고:** `pyproject.toml`의 `project.license` 테이블 문법에 대한 deprecation warning(`2027-Feb-18` 기한)은 `setuptools>=68` 호환 유지를 위해 현 단계에서 유지함.
2. **네트워크 환경 의존성 (`P2-G2`):** Bybit 공개 API 실호출 스모크는 실행 환경의 지역 제한/HTTP `403`/`451` 정책 영향을 받으며, 자동화 CI 스위트는 외부 네트워크 없이 결정론적으로 동작하도록 격리 유지함.
3. **Phase 3 착수 계약:** Phase 3 백테스트·지표 엔진은 [PHASE2_ACCEPTANCE.md](./PHASE2_ACCEPTANCE.md)에 따라 스냅샷(`snapshots/*.parquet`) 기반 입력과 `AvailabilityMode` / `filter_available_candles`를 통해서만 시계열을 소비해야 함.
