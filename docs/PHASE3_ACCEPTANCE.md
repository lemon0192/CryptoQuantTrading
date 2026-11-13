# Phase 3 검수 기록 (v0.3.0 — 지표 · 전략 · 예측 계약)

> **기준 날짜:** 2026-11-13  
> **대상 버전:** `0.3.0`  
> **관련 ADR:** [ADR-0004](./decisions/0004-phase3-strategy-and-forecast-contracts.md)

## 1. 구현 범위 (`P3-A` ~ `P3-E`)

- **P3-A (전략/관측 불변 계약):**
  - `Observation`, `Signal`, `SignalSide`, `TargetPosition`, `StrategyConfig`, `PureStrategy`, `generate_from_candles` 구현([contracts.py](../src/cryptoquanttrading/core/strategies/contracts.py)).
  - 기존 Phase 0 `domain.contracts.TargetPosition`/`Strategy` Protocol 호환 유지(`@runtime_checkable` 보강).
  - `core/` 패키지 전체의 DB/HTTP/GUI/storage/adapter import 차단을 AST 테스트로 검증.
- **P3-B (순수 기술적 지표):**
  - `Decimal` 기반 `sma`/`sma_series`, Wilder `rsi`/`rsi_series`, `donchian`/`donchian_series`, `GapPolicy`(`reject`/`allow_gaps`), `IndicatorStatus` 구현([technical.py](../src/cryptoquanttrading/core/indicators/technical.py)).
  - 수작업 검산값 일치, 워밍업 미만 `None` + 사유 반환, 미래 봉 변경 시 과거 지표 불변 검증.
- **P3-C (내장 규칙 전략 4종):**
  - `BuyAndHoldStrategy`, `SmaCrossStrategy`, `DonchianBreakoutStrategy`, `RsiMeanReversionStrategy` 구현([builtin.py](../src/cryptoquanttrading/core/strategies/builtin.py)).
  - 동일 스냅샷·파라미터 기준 100% 결정론적 신호 출력 검증.
- **P3-D (레지스트리 · Snapshot → Signal CLI):**
  - `StrategyRegistry`, `default_strategy_registry`, `evaluate_snapshot_signals`([registry.py](../src/cryptoquanttrading/core/strategies/registry.py)), SHA256 검증 기반 `load_snapshot_candles`([snapshots.py](../src/cryptoquanttrading/storage/snapshots.py)), 애플리케이션 서비스([signals.py](../src/cryptoquanttrading/data/signals.py)), `cqt strategies` 및 `cqt signal` CLI 추가([cli.py](../src/cryptoquanttrading/cli.py)).
  - 미래 구간(`t6..t9`) 가격을 극단적으로 변경해도 과거 구간(`t0..t5`) 신호가 4개 전략 모두에서 불변임을 검증.
- **P3-E (예측·시나리오·근거·의사결정 스키마):**
  - `Forecast`, `Scenario`, `Evidence`, `Decision`, `ActionPlan` 불변 스키마 구현([schemas.py](../src/cryptoquanttrading/core/forecasts/schemas.py)).
  - 확률 합계 1, 미래 근거 차단, 미확인 소문/unknown 시각 엄격 리플레이 제외, `WAIT`/`NO_TRADE` 비중 0 강제, `simulation_only=True` 불변식 검증.

## 2. 검증 결과 (`v0.3.0`)

| 항목 | 실행 명령 | 결과 | 비고 |
|---|---|---|---|
| editable 설치 & 정합성 | `pip install -e ".[dev]"` / `pip check` | 통과 | `cryptoquanttrading==0.3.0`, `No broken requirements found.` |
| 바이트코드 컴파일 | `python -m compileall -q src` | 통과 | 오류 없음 |
| 전체 자동 테스트 | `CQT_REQUIRE_STORAGE_DEPS=1 python -m pytest -q` | **123 passed, 0 failed, 0 skipped** | Phase 0–3 전체 회귀 + 신규 테스트 25건 |
| 정적 분석 | `ruff check .` | 통과 | `All checks passed!` |
| CLI / 버전 / 상태 | `cqt version`, `cqt doctor --json`, `cqt strategies --json` | 통과 | `version: "0.3.0"`, `phase: 3`, `live_trading_enabled: false` |
| 원격 GitHub Actions CI | PR 기준 4개 매트릭스 (Ubuntu/Windows × 3.12/3.13) | 검증 예정 | 커밋/PR 푸시 후 최종 확인 기록 |

## 3. 제한사항 및 Phase 4 전제 조건

- **체결·원장 엔진 미구현:** Phase 3은 지표·신호·예측 계약까지만 다루며, `T`봉 종가 신호를 `T+1`봉 시가 이후에 체결하고 현금/수수료/슬리피지를 정산하는 회계·백테스트 엔진은 Phase 4(`P4-A` ~ `P4-E`)에서 구현합니다.
- **AI 모델/외부 LLM 어댑터 미포함:** `Forecast` 스키마 계약이 고정되었으며 실제 규칙/Mock/로컬 LLM 어댑터 연동은 Phase 6에서 구현합니다.
- **비실거래 원칙 유지:** `live_trading_enabled: false`가 유지되며 주문 실행 엔드포인트나 API 키는 존재하지 않습니다.
