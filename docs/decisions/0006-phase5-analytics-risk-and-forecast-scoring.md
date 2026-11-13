# ADR-0006: Phase 5 리스크·성과 분석·비용 스트레스·예측 검증 분리 성적표

- 상태: 승인됨 (Phase 5 `v0.5.0`)
- 날짜: 2026-11-13
- 관련 문서: [BACKTEST_SPEC.md](../BACKTEST_SPEC.md), [ARCHITECTURE.md](../ARCHITECTURE.md), [0005-phase4-shared-virtual-execution-core.md](./0005-phase4-shared-virtual-execution-core.md)

## 배경

매매 전략의 실현 수익성, 위험 조정 성과, 그리고 AI/예측 모델의 확률적 예측 적중도는 본질적으로 서로 다른 질문이다. 예를 들어 높은 방향 적중률(예: 60%)이 양의 거래 수익률(예: 20%)을 자동으로 의미하지 않으며, 표본 부족·변동성 0·무손실 거래 등으로 분모가 0인 지표를 임의로 `0`으로 대체하면 과신과 잘못된 연구 결론으로 이어진다.

## 결정

1. **정직한 스칼라 계약 (`MetricValue`) 및 `Decimal` 정밀도**
   - 모든 계산 불능/표본 부족 지표는 숫자 `0`으로 대체하지 않고 `MetricValue(status=MetricStatus.NA, value=None, reason=...)`로 표기한다.
   - 지수/제곱근 계산(`CAGR`, `Sharpe`, `Sortino`, 연환산 변동성)은 50자리 정밀도 `decimal.localcontext()`에서 순수 `Decimal` 연산(`decimal_pow`, `decimal_sqrt`)으로 수행한다.
2. **암호화폐 24/7 연율화 명세(`AnnualizationSpec`) 및 계산 정의 동봉**
   - 기본 달력은 365일/년(`periods_per_year`: `1d=365`, `4h=2190`, `1h=8760` 등)을 사용하며, `annual_risk_free_rate` 및 기하 일수 환산 `per_period_risk_free_rate`를 모든 JSON/CSV 보고서에 함께 포함한다.
   - `PerformanceReport`와 CSV 출력(`summary.csv`, `equity.csv`, `trades.csv`, `stress.csv`)은 `METRIC_DEFINITIONS`와 `fee_bps`/`slippage_bps` 비용 가정을 직접 포함한다.
3. **원장 대사 기반 비용 전/후 귀속 및 스트레스 재시뮬레이션 분리**
   - `analyze_trades`는 `CompletedTrade`, `OpenPositionValuation`, `Fill`과 `SpotWalletLedger` 항등식 일치를 강제한 뒤 수수료·슬리피지 비용 드래그(`gross_before_all_costs` vs `gross_of_fees` vs `net`)를 집계한다.
   - 수수료/슬리피지 변화에 따른 주문 수량/체결 경로 변화는 `run_cost_stress_report`에서 0/0 bps 기준선 및 배수 스트레스 시나리오를 실제 재실행해 비교한다.
4. **예측 성적표와 포트폴리오 성적표의 엄격 분리 + 미래 레이블 차단**
   - `PerformanceReport(scorecard_type="portfolio_return_and_risk")`와 `ForecastEvaluationReport(scorecard_type="forecast_accuracy_and_calibration")`를 독립 모듈과 독립 스코어카드로 분리한다.
   - `ForecastOutcome`은 `evaluated_at >= expires_at > forecast_as_of`를 강제하며, `evaluate_forecasts`는 `evaluation_as_of`/`MarketClock` 이후 레이블과 `expires_at` 미도래 평가를 `SimulationError`로 차단하고, `causal_expanding_prior` 기준선 역시 `outcome.evaluated_at <= forecast.as_of`인 과거 관측치만 반영한다.

## 결과

- `core/analytics`는 DB/HTTP/GUI/실주문 의존성이 전혀 없는 순수 `Decimal` 계산 코어로 유지된다.
- JSON/CSV 보고서 및 `cqt report` CLI가 스냅샷 기반 백테스트와 비용 스트레스 분석을 재현 가능하게 출력한다.
- Phase 6(실험 비교·Grid/Walk-Forward·AI 맥락 분석)과 Phase 7(블라인드 리플레이·자율 모의매매)이 본 성적표 계약을 직접 소비할 수 있다.
