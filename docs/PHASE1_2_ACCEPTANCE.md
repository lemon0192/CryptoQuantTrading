# Phases 1–2 검수 기록 (v0.2.0)

## 범위

- **P1:** Bybit V5 public spot OHLCV, API 응답 구조·가격 문자열 파싱, 최대 1000봉 시간 분할, 재시도, 캔들 완료 체크, 원본 아카이브, 중단 후 재실행, 동일 요청 중복 방지
- **P2:** SQLite 정규화 캔들 스테이징, 누락/중복/값 충돌 품질 검사, Parquet 불변 스냅샷 + SHA256, DuckDB 조회, 원본 및 스냅샷 메타데이터
- 미구현: 실거래/모의거래, 파생시장, 뉴스/거시경제, 자동 가격 정정, 수집 작업 동시 실행 지원

## 검증 결과 (2026-11-13)

| 항목 | 결과 | 비고 |
|---|---|---|
| Phase 0 회귀 | 통과 | 40개 기존 테스트 |
| P1 API 페이징/정렬/UTC | 통과 | 가짜 API 응답 사용 |
| P1 API 실패·재시도 | 통과 | 429/네트워크/retCode 모의 |
| P1 이어받기·중복 방지 | 통과 | 중간 실패 후 복구 시뮬레이션 |
| P2 SQLite 저장·재개방 | 통과 | 실제 SQLite (stdlib) |
| P2 데이터 누락·중복 검사 | 통과 | 실제 데이터 모델 |
| P2 충돌 검출·트랜잭션 | 통과 | 기존 값 불변 유지 확인 |
| P2 Parquet 스냅샷 통합 | **미실행** | PyArrow/duckdb 설치 불가, pytest 테스트 모듈 skip |
| P2 DuckDB 스냅샷 조회 | **미실행** | 동일 사유 |
| Windows 개발환경 설치 | **미실행** | Windows 현지 확인 필요 |
| Bybit 실제 네트워크 호출 | **미실행** | 실행환경 네트워크 차단 |
| Ruff | **미실행** | ruff 설치 불가 |
| Python compileall / doctor | 통과 | Python 3.13.5 환경 |

**전체 로컬 결과:** `75 passed, 1 skipped` (`tests/test_snapshot.py` 테스트 모듈 통째로 skip, 내부에 통합 테스트 3개).

GitHub Actions는 Ubuntu/Windows × Python 3.12/3.13으로 실행하고 `CQT_REQUIRE_STORAGE_DEPS=1`을 사용하여 통합 모듈이 실수로 skip되지 않도록 합니다. **CI가 실제로 통과했다는 뜻은 아닙니다.** 저장소에 업로드 후 결과를 확인하세요.

## 검수 절차

1. 새 Python 3.12 또는 3.13 가상환경에서 `python -m pip install -e ".[dev]"` 설치.
2. `python -m ruff check .` + `python -m pytest -q` 실행. 1 skip이 남아 있으면 의존성 설치 상태 확인.
3. `python -m cryptoquanttrading collect --symbol BTCUSDT --timeframe 1h --start 2026-11-01 --end 2026-11-03 --json` 실행.
4. 직전 명령 재실행: `fetched_windows=0`인지 확인(데이터 구간이 정상 완전한 경우).
5. `quality ... --json`: `complete: true`, `missing_count: 0`인지 확인.
6. `snapshots --json`에서 snapshot ID 확인; `query-snapshot` 실행; 샘플 값·시간 범위와 SHA256 확인.
7. 인터넷 연결을 끊고 `quality`와 `query-snapshot` 실행해 조회가 로컬에서 정상인지 확인.
8. GitHub Actions CI 녹색 확인 후 Phase 3 착수.

## 실패 정책

- 정상이 아닌 `retCode`, HTTP 오류, 잘못된 데이터에는 명시적 오류를 반환.
- 데이터가 누락되면 명시적인 `--allow-gaps` 없이는 스냅샷 생성 거부.
- 기존 가격과 상충하는 새 값은 자동 덮어쓰기 금지. 사후 정정 절차는 아직 구현되지 않음.
- `RawPage` 원본 파일이 기록되고 SQLite 커밋 중단 시 참조되지 않는 JSON 파일이 남을 수 있으나, 논리적 캔들 데이터는 SQLite 트랜잭션으로 관리.
- 이미 완전한 시계열 구간은 API를 다시 호출하지 않으므로 거래소의 과거 데이터 정정 반영은 자동화되지 않음.
