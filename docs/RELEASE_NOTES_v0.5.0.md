# CryptoQuantTrading v0.5.0 — Phase 5 리스크·성과·예측 검증

## 주요 포함 내역

- **P5-A 수익률 · 낙폭 · 회복 기간 분석 (`core.analytics.common`, `core.analytics.returns`):**
  - `MetricValue` (`CALCULATED` / `NA` + 사유), 50자리 정밀 `decimal_pow`/`decimal_sqrt`.
  - `ReturnMetrics` (누적 수익률, 365일 캘린더 연환산 CAGR), `DrawdownSummary` (수중곡선, MDD, `peak_to_recovery`·`trough_to_recovery` 및 미회복 경고).
- **P5-B 위험 조정 성과 지표 (`core.analytics.ratios`):**
  - `AnnualizationSpec` (타임프레임별 연간 봉 수 및 기하 무위험 수익률 명세)와 `Sharpe`, `Sortino`, `Calmar` 비율, 계산 불가 시 `N/A + 사유` 및 소표본 경고.
- **P5-C 거래 원장 통계 및 비용 전/후 귀속 (`core.analytics.trades`):**
  - 승률, 손익비(Payoff Ratio), 기대손익(Expectancy), Profit Factor(세전/순), `CostAttribution` (`net` vs `gross_of_fees` vs `gross_before_all_costs`) 및 `SpotWalletLedger` 항등식 일치 검증.
- **P5-D JSON/CSV 보고서 및 비용·슬리피지 스트레스 (`core.analytics.reports`, `data.analytics`, `cli`):**
  - `PerformanceReport`, `run_cost_stress_report` (`0/0 bps` 무비용 기준선 포함), 계산 정의(`METRIC_DEFINITIONS`) 및 비용 가정이 동봉된 JSON / `summary.csv` / `equity.csv` / `trades.csv` / `stress.csv`, `cqt report` CLI.
- **P5-E 예측 정확도 · Brier Score · 확률 보정 · 기권율 · 기준 모델 평가 (`core.analytics.forecasts`):**
  - `ForecastOutcome`, `resolve_forecast_outcome`, `evaluate_forecasts`, `CalibrationBin` / ECE, `uniform_random` & 인과적 `causal_expanding_prior` 기준선 비교, `strict_replay_only` 미확인 소문 제외, `expires_at`/`evaluation_as_of` 미래 레이블 차단.

## 안전성 및 호환성

- `PerformanceReport`(`portfolio_return_and_risk`)와 `ForecastEvaluationReport`(`forecast_accuracy_and_calibration`)를 분리하여 방향 적중률과 매매 수익률을 혼동하지 않습니다.
- `core/` AST 순수성 검사(DB/네트워크/GUI/어댑터 import 금지) 및 `live_trading_enabled: false` 비실거래 원칙을 유지합니다.
