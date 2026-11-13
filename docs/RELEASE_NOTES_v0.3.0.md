# CryptoQuantTrading v0.3.0 — Phase 3 지표 · 전략 · 예측 데이터 계약

## 주요 포함 내역

- **P3-A 순수 전략 계약 (`cryptoquanttrading.core.strategies.contracts`):**
  - 시점 불변 `Observation`, `Signal`, `SignalSide`, `TargetPosition`, `StrategyConfig`, `PureStrategy`, `generate_from_candles`.
  - Phase 0 `domain.contracts` 프로토콜과 하위 호환 유지, `core/` 패키지 I/O·DB·GUI·주문 격리.
- **P3-B 기술적 지표 (`cryptoquanttrading.core.indicators`):**
  - `Decimal` 기반 `sma`, Wilder `rsi`, `donchian` (`include_current` 전환 지원), 명시적 `GapPolicy` 및 워밍업 부족 `None`+사유 반환.
- **P3-C 내장 규칙 전략 4종 (`cryptoquanttrading.core.strategies.builtin`):**
  - `BuyAndHoldStrategy`, `SmaCrossStrategy`, `DonchianBreakoutStrategy`, `RsiMeanReversionStrategy` (현물 Long/Flat, 상태 비보유 순수 평가).
- **P3-D 전략 레지스트리 및 Snapshot → Signal CLI:**
  - `default_strategy_registry()`, `evaluate_snapshot_signals`, `load_snapshot_candles`, `run_snapshot_signals`, `cqt strategies`, `cqt signal`.
  - 스냅샷 SHA256 무결성 및 `raw_pages` 원천 `observed_at` 기반 시점 검증 지원.
- **P3-E 예측 · 시나리오 · 근거 계약 (`cryptoquanttrading.core.forecasts`):**
  - `Forecast`, `Scenario`, `Evidence`, `Decision`, `ActionPlan` 불변 스키마 (확률 합계 `1`, 미래 근거 차단, `WAIT`/`NO_TRADE` 비중 0 강제, `simulation_only=True`).

## 안전성 및 호환성

- `schema_meta.version = 1` 및 Phase 2 Parquet 스냅샷 형식을 변경하지 않아 기존 `v0.2.x` 스냅샷과 호환됩니다.
- 백테스트 체결/가상지갑(Phase 4)과 실거래 주문 기능은 포함되지 않았으며 `live_trading_enabled: false`를 유지합니다.
