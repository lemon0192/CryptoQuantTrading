# CryptoQuantTrading v0.4.0 — Phase 4 백테스트 · 가상 실행 공통 코어

## 주요 포함 내역

- **P4-A 시간 순 이벤트 및 T+1 체결 계약 (`core.backtest.contracts`):**
  - `TimelineEvent`, `OrderIntent`, `ExecutionRule`, `Fill`, `RejectedOrder`, `validate_execution_timing`, `validate_chronological_events`.
  - 신호 확정 시각(`signal_known_at`) 이전 봉 체결 원천 차단.
- **P4-B 현물 Long/Flat 가상 지갑·원장 (`core.backtest.ledger`):**
  - `SpotWalletLedger`, `Position`, `LedgerEntry`, `EquityPoint` 및 전 체결·종가 회계 항등식 대사 검증.
- **P4-C 체결 규칙 모델 (`core.backtest.execution`):**
  - 불리한 방향 슬리피지, 양방향 수수료(`fee_bps`), 로트 단위(`qty_step`) 내림, 최소 주문 수량/금액·잔고 제한 및 명시적 거절 기록.
- **P4-D 백테스트 엔진 및 `cqt backtest` CLI (`core.backtest.engine`, `data.backtest`):**
  - `VirtualExecutionSession`, `run_backtest`, `run_snapshot_backtest`, `CompletedTrade`, `OpenPositionValuation`, `BacktestResult`, `cqt backtest`.
- **P4-E 주입형 시계 및 증분 실행 (`core.backtest.clock`):**
  - `MarketClock`, `SimulatedMarketClock`, `LiveMarketClock`, 원자적 `ensure_reachable` 검사 및 `advance_one_bar` 증분-배치 100% 동등성.

## 안전성 및 호환성

- `schema_meta.version = 1` 및 Phase 2 Parquet 스냅샷 포맷·Phase 3 전략 계약을 그대로 재사용하며 하위 호환성을 유지합니다.
- 모든 `OrderIntent`와 `Fill`은 `simulation_only=True`이며 `live_trading_enabled: false`를 유지합니다.
