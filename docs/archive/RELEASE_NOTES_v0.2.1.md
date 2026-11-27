# CryptoQuantTrading v0.2.1 — Phase 2 Gate Closeout

## 요약

`v0.2.1`은 `v0.2.0` 이후 진행한 Phase 2 게이트(`P2-G1` ~ `P2-G5`)의 전체 검증, 예외 처리 보강, 시점 가용성 계약 명세화를 마감하는 유지보수 릴리스입니다.

## 주요 변경 내역

- **CI 및 테스트 게이트 (`P2-G1`):**
  - Ruff 정적 분석 오류 24건 일괄 해소, `.github/workflows/ci.yml`에 `workflow_dispatch` 및 `python -m pip check` 추가.
  - `CQT_REQUIRE_STORAGE_DEPS=1` 환경에서 `skipped` 테스트가 발생하면 pytest를 실패 처리하는 게이트 훅(`tests/conftest.py`) 적용.
- **Bybit V5 어댑터 견고화 (`P2-G2`):**
  - HTTP `403`/`451` 접근·지역 제한 응답의 불필요한 재시도 차단(즉시 `DataSourceError`) 및 `HTTPException`/`ssl.SSLError` 재시도 보강.
  - 실거래소 공개 API 스모크 검증(단일 창, 반복 수집 멱등성, >1000봉 다중 창 분할, 부분 구간 이어받기, 다중 타임프레임) 완료.
- **스냅샷·오프라인 무결성 보강 (`P2-G3`):**
  - 크래시 이후 미등록 정상 Parquet 복구, 손상/충돌 고아 Parquet 거부, 안전하지 않은 경로·`limit` 범위 방어, 오프라인 조회 검증 완료.
- **시간 가용성 모드 및 원천 근거 API (`P2-G4`):**
  - `AvailabilityMode` (`theoretical_reconstruction`, `strict_observed`), `effective_available_at`, `is_candle_available`, `filter_available_candles` 추가.
  - `SQLiteCatalog.list_raw_pages` 추가 및 부동소수점 없는 `_EPOCH` 정수 밀리초 변환 통일, `_parse_candle`의 `observed_at` UTC 검증 추가.
  - [ADR-0003](./decisions/0003-time-semantics-and-availability-modes.md) 및 [DATA_CONTRACT.md](./DATA_CONTRACT.md) 8절 반영.
- **릴리스·검수 정리 (`P2-G5`):**
  - 패키지/CLI 버전을 `0.2.1`로 갱신하고 [PHASE2_ACCEPTANCE.md](./PHASE2_ACCEPTANCE.md), [PHASE2_GATE_REPORT.md](./PHASE2_GATE_REPORT.md), [ROADMAP.md](./ROADMAP.md) 마감.

## 안전성 및 호환성

- `schema_meta.version = 1` 및 Parquet 스키마(Decimal UTF-8 문자열 + UTC int64 밀리초)를 변경하지 않아 `v0.2.0` 스냅샷과 호환됩니다.
- 공개 Bybit GET API만 사용하며, `live_trading_enabled: false`가 유지됩니다. 실거래·주문 제출 기능은 없습니다.
