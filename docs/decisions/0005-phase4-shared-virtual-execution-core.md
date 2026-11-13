# ADR-0005: Phase 4 백테스트·가상실행 공통 코어 및 T+1 시가 체결 계약

- 상태: 승인됨 (Phase 4 `v0.4.0`)
- 날짜: 2026-11-13
- 관련 문서: [BACKTEST_SPEC.md](../BACKTEST_SPEC.md), [ARCHITECTURE.md](../ARCHITECTURE.md), [0004-phase3-strategy-and-forecast-contracts.md](./0004-phase3-strategy-and-forecast-contracts.md)

## 배경

Phase 4 백테스트 엔진과 향후 Phase 7 Forward Paper Trading이 서로 다른 체결 규칙이나 장부 계산을 사용하면 백테스트 결과를 실모의 환경으로 전이해 검증할 수 없다. 또한 미래 봉 참조 없는 결정론적 실행을 아키텍처 차원에서 보장해야 한다.

## 결정

1. **공통 증분 실행 세션 (`VirtualExecutionSession.advance_one_bar`)**
   - 배치 백테스트(`run_backtest`)와 실시간/리플레이 스트리밍 소비자 모두가 동일한 `VirtualExecutionSession`과 `ExecutionRule`, `execute_order_at_bar`, `SpotWalletLedger`를 공유한다.
   - `VirtualExecutionSession`은 지금까지 전달된 과거 봉 목록만 보관하며 전체 미래 배열에 접근하지 않는다.

2. **`T`봉 종가 신호 → `T+1`봉 시가 이후 체결 원칙**
   - `validate_execution_timing` 및 `Fill.__post_init__`는 `execution_bar.open_time >= order.signal_known_at`을 강제해 신호가 생성된 동일 봉 시가로 소급 체결되는 Lookahead를 원천 차단한다.
   - 마지막 봉 종료 시점에 생성된 미체결 주문은 다음 봉 부재로 인해 체결하지 않고 `pending_order_at_end`로 남기며, 열린 포지션에 대해 가짜 청산 거래를 생성하지 않고 `OpenPositionValuation`으로 평가한다.

3. **현물 Long/Flat 이중 장부 대사 (`SpotWalletLedger`) 및 원자적 시계 pre-check**
   - 음수 현금, 공매도(음수 수량), 중복 `order_id`/`fill_id`를 즉시 거부하며 모든 체결 후 회계 항등식(`equity == initial_cash + realized_pnl + unrealized_pnl - total_fees`)을 검증한다.
   - 주입 가능한 `MarketClock`(`SimulatedMarketClock`, `LiveMarketClock`)은 `ensure_reachable` pre-check를 통해 미종료/미래 봉 입력 시 지갑·이력·이벤트 상태를 부분 변경하지 않고 원자적으로 거부한다.

4. **비실거래 격리 유지**
   - `OrderIntent`와 `Fill`은 `simulation_only=True` 불변식을 강제하며 `core/backtest`에는 네트워크/DB/실주문 의존성이 없다.

## 결과

- `cqt backtest`와 증분 스트리밍(`advance_one_bar`)이 비트 단위로 동일한 체결·원장·자산곡선 결과를 생성한다.
- Phase 5 성과·위험 분석 및 Phase 7 Paper Trading이 본 공통 코어 위에 직접 구축될 수 있다.
