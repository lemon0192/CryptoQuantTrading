# Phase 2 검수 기록 (v0.2.1 — Phase 2 Gate 마감)

> **기준 날짜:** 2026-11-13  
> **대상 버전:** `0.2.1`  
> **상세 게이트 리포트:** [PHASE2_GATE_REPORT.md](./PHASE2_GATE_REPORT.md)

## 1. Phase 2 범위 및 완료 기준 (`P2-G1` ~ `P2-G5`)

- **P2-G1 (CI · 의존성 · 통합 테스트 정비):** Python 3.12/3.13 × Linux/Windows 4개 CI 매트릭스 green, Ruff 24건 해소, `pip check` 추가, `CQT_REQUIRE_STORAGE_DEPS=1` 시 `skip=0` 강제 게이트 및 CLI/DuckDB 회귀 테스트 추가.
- **P2-G2 (Bybit V5 공개 현물 실연동 스모크):** `https://api.bybit.com/v5/market/kline` 대상 단일 창, 반복 수집 멱등성(`fetched_windows=0`), >1000봉 다중 창 분할, 부분 구간 이어받기, 다중 심볼/타임프레임(`BTCUSDT`/`ETHUSDT`, `1m`/`5m`/`15m`/`1h`/`4h`/`1d`) 실호출 검증 및 HTTP `403`/`451`/네트워크 예외 처리 보강.
- **P2-G3 (Parquet/DuckDB 실스냅샷 · 오프라인 검증):** 실제 Bybit 수집 데이터의 Parquet SHA256 무결성 및 DuckDB 수치 일치, 프록시 차단 오프라인 환경 `quality`/`query-snapshot` 동작 확인, 크래시 복구·충돌 거부·경로/limit 방어 통합 테스트 보강.
- **P2-G4 (시점 가용성 · 원천 근거 · 불변 정책 ADR):** [ADR-0003](./decisions/0003-time-semantics-and-availability-modes.md) 및 [DATA_CONTRACT.md](./DATA_CONTRACT.md) 8절 반영, `AvailabilityMode`(`theoretical_reconstruction` / `strict_observed`), `effective_available_at`, `is_candle_available`, `filter_available_candles`, `SQLiteCatalog.list_raw_pages`, 정수 `_EPOCH` 밀리초 변환 구현 및 검증.
- **P2-G5 (`v0.2.1` 마감 · Phase 3 계약 고정):** 버전 `0.2.1` 일괄 반영, 전체 검증 재확인, 릴리스 노트 및 Phase 3 입력 계약 문서화.

## 2. 검증 결과 요약 (`v0.2.1`)

| 항목 | 실행 방법 | 결과 | 비고 |
|---|---|---|---|
| 의존성 정합성 | `pip check` | 통과 | `No broken requirements found.` |
| 바이트코드 컴파일 | `python -m compileall -q src` | 통과 | 오류 없음 |
| 전체 자동 테스트 | `CQT_REQUIRE_STORAGE_DEPS=1 python -m pytest -q` | **98 passed, 0 failed, 0 skipped** | 단위 + SQLite/Parquet/DuckDB 통합 포함 |
| 정적 분석 | `ruff check .` | 통과 | `All checks passed!` |
| CLI / 환경 점검 | `python -m cryptoquanttrading doctor --json` / `version` | 통과 | `version: "0.2.1"`, `pyarrow_available: true`, `duckdb_available: true`, `live_trading_enabled: false` |
| Bybit 실연동 스모크 | `P2-G2` 임시 디렉터리 실호출 | 통과 | 48봉/24봉/1080봉 다중 창·이어받기·다중 타임프레임 확인 |
| 오프라인 스냅샷 검증 | `P2-G3` 프록시 차단 오프라인 실행 | 통과 | SHA256 + DuckDB 수치·`quality`/`query-snapshot` 확인 |

## 3. Phase 3 착수 시 고정되는 데이터 · 시간 계약

Phase 3(지표·신호·전략 엔진) 구현은 아래 계약을 변경하지 않고 전제로 삼습니다.

1. **스냅샷 기반 재현성:** 백테스트·리서치 입력은 `snapshots/*.parquet` + `snapshots.parquet_sha256`로 검증된 불변 스냅샷을 기본 소스로 사용합니다.
2. **원천 근거 추적:** 필요 시 `SQLiteCatalog.list_raw_pages(market, timeframe, start, end)`로 `raw_pages`의 `observed_ms`, `relative_path`, `payload_sha256`을 조회해 관측 시점을 역추적합니다.
3. **미래 정보 차단 (`AvailabilityMode`):**
   - 과거 이론 재구성은 `AvailabilityMode.THEORETICAL_RECONSTRUCTION`(`known_at = available_at or close_time`),
   - 엄격 관측 시점 기반 검증은 `AvailabilityMode.STRICT_OBSERVED`(`observed_at >= close_time` 필수, `max(known_at, observed_at)`)를 사용합니다.
   - 전략·지표 평가 시점 `as_of`에는 항상 `is_candle_available` / `filter_available_candles` 규칙(`available <= as_of`)을 준수합니다.
4. **불변 충돌 거부 & 비실거래 원칙:** `candles` 키 충돌은 `DataIntegrityError`로 거부하며, `live_trading_enabled`는 항상 `false`를 유지하고 실주문 기능은 구현·활성화하지 않습니다.
