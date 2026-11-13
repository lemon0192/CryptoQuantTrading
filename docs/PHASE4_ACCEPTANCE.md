# Phase 4 검수 기록 (v0.4.0 — 백테스트 · 가상 실행 공통 코어)

> **기준 날짜:** 2026-11-13  
> **대상 버전:** `0.4.0`  
> **관련 ADR:** [ADR-0005](./decisions/0005-phase4-shared-virtual-execution-core.md)

## 1. 구현 범위 (`P4-A` ~ `P4-E`)

- **P4-A (시간 순 이벤트 · 주문 의도 · 체결 계약):**
  - `TimelineEvent`, `validate_chronological_events`, `OrderIntent`, `ExecutionRule`, `Fill`, `RejectedOrder`, `validate_execution_timing` 구현([contracts.py](../src/cryptoquanttrading/core/backtest/contracts.py)).
  - `T`봉 종가 신호(`signal_known_at`)는 `T+1`봉 시가(`bar_open_time >= signal_known_at`) 이후에만 체결 가능하며, 동일 봉 체결·역행 타임스탬프·유리한 방향 슬리피지·`simulation_only=False`를 즉시 거부.
- **P4-B (현물 Long/Flat 가상 지갑 및 대사 원장):**
  - `Position`, `LedgerEntry`, `EquityPoint`, `SpotWalletLedger` 구현([ledger.py](../src/cryptoquanttrading/core/backtest/ledger.py)).
  - 매 체결 및 종가 평가마다 `cash >= 0`, `quantity >= 0`, 중복 주문/체결 거부, 장부 현금/수량 흐름 및 회계 항등식(`equity = initial_cash + realized_pnl + unrealized_pnl - total_fees`) 검증.
- **P4-C (수수료 · 슬리피지 · 최소 거래 · 잔고 제한 체결기):**
  - `execute_order_at_bar` 구현([execution.py](../src/cryptoquanttrading/core/backtest/execution.py)).
  - BUY/SELL 불리한 방향 슬리피지, 수수료 포함 가용 현금 상한, `qty_step` 내림(`ROUND_FLOOR`) 양자화, `min_qty`/`min_order_notional`/무포지션 매도 거절 사례를 수작업 검산값과 대조 검증.
- **P4-D (백테스트 엔진 · 매매/자산곡선 기록 · CLI):**
  - `CompletedTrade`, `OpenPositionValuation`, `BacktestResult`, `VirtualExecutionSession`, `run_backtest`([engine.py](../src/cryptoquanttrading/core/backtest/engine.py)), 스냅샷 연계 서비스([backtest.py](../src/cryptoquanttrading/data/backtest.py)), `cqt backtest` CLI([cli.py](../src/cryptoquanttrading/cli.py)) 구현.
  - 고정 Golden 데이터 수작업 검산, 미청산 포지션 가짜 청산 금지, SHA256 변조 스냅샷 거부 검증.
- **P4-E (주입 가능한 `MarketClock` 및 증분 `advance_one_bar`):**
  - `MarketClock`, `SimulatedMarketClock`, `LiveMarketClock`([clock.py](../src/cryptoquanttrading/core/backtest/clock.py)) 및 `VirtualExecutionSession` 통합.
  - 1봉씩 스트리밍(`advance_one_bar`) 실행 결과와 배치 `run_backtest` 결과의 100% 일치, 미래 봉 변경/미제공 상태에서의 Prefix 결정론, `LiveMarketClock` 미래 봉 원자적 차단 검증.

## 2. 검증 결과 (`v0.4.0`)

| 항목 | 실행 명령 | 결과 | 비고 |
|---|---|---|---|
| editable 설치 & 정합성 | `pip install -e ".[dev]"` / `pip check` | 통과 | `cryptoquanttrading==0.4.0`, `No broken requirements found.` |
| 바이트코드 컴파일 | `python -m compileall -q src` | 통과 | 오류 없음 |
| 전체 자동 테스트 | `CQT_REQUIRE_STORAGE_DEPS=1 python -m pytest -q` | **137 passed, 0 failed, 0 skipped** | Phase 0–4 전체 + 신규 테스트 14건 |
| 정적 분석 | `ruff check .` | 통과 | `All checks passed!` |
| CLI / 버전 / 상태 | `cqt version`, `cqt doctor --json`, `cqt backtest ... --json` | 통과 | `version: "0.4.0"`, `phase: 4`, `live_trading_enabled: false` |
| 원격 GitHub Actions CI | PR #4 (Ubuntu/Windows × 3.12/3.13) | 검증 중 | PR 푸시 후 4개 매트릭스 확인 |

## 3. 제한사항 및 Phase 5 전제 조건

- **성과/위험 비율 미포함 (Phase 5 범위):** MDD, Sharpe/Sortino/Calmar, 승률/Profit Factor, 비용 스트레스 테스트, Brier Score 예측 검증은 Phase 5(`core/analytics`)에서 본 `BacktestResult` 및 Phase 3 `Forecast`를 입력으로 구현합니다.
- **단일 현물 Long/Flat:** 무차입/무레버리지 현물 단일 종목 기준이며, 파생상품/멀티애셋 포지션 정산은 추후 버전 범위입니다.
- **비실거래 원칙 유지:** `live_trading_enabled: false` 유지, 거래소 실주문 엔드포인트 없음.
