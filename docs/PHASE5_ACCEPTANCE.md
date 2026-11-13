# Phase 5 검수 기록 (v0.5.0 — 리스크·성과·예측 검증)

> **기준 날짜:** 2026-11-13  
> **대상 버전:** `0.5.0`  
> **관련 ADR:** [ADR-0006](./decisions/0006-phase5-analytics-risk-and-forecast-scoring.md)

## 1. 구현 범위 (`P5-A` ~ `P5-E`)

- **P5-A (누적·연환산 수익률 · MDD · 낙폭 회복 기간):**
  - `MetricValue`, `MetricStatus`, `decimal_pow`, `decimal_sqrt`([common.py](../src/cryptoquanttrading/core/analytics/common.py)) 및 `ReturnMetrics`, `DrawdownPoint`, `DrawdownEpisode`, `DrawdownSummary`, `compute_return_metrics`, `compute_drawdown_summary`, `analyze_returns`, `analyze_drawdowns`([returns.py](../src/cryptoquanttrading/core/analytics/returns.py)) 구현.
  - 365일 캘린더 기준 CAGR, 수중곡선(`1 - equity / peak`), 최대낙폭(MDD), `peak_to_recovery`/`trough_to_recovery` 회복 기간(미회복 시 `None` 및 사유 표기)을 수작업 수치와 대조 검증([test_analytics_returns.py](../tests/test_analytics_returns.py)).
- **P5-B (Sharpe · Sortino · Calmar · 연율화 단위/무위험 수익률 명세):**
  - `AnnualizationSpec`, `RiskAdjustedRatios`, `compute_risk_adjusted_ratios`, `analyze_risk_adjusted_ratios`([ratios.py](../src/cryptoquanttrading/core/analytics/ratios.py)) 구현.
  - 타임프레임별 연간 봉 수(예: `1d=365`, `1h=8760`), 기하 무위험 수익률 변환(`geometric_per_period`), 표본 부족/변동성 0/하방편차 0/MDD 0 시 `N/A + 사유` 반환, 소표본 통계 불확실성 경고 검증([test_analytics_ratios.py](../tests/test_analytics_ratios.py)).
- **P5-C (승률 · 손익비 · 기대손익 · Profit Factor · 비용 전/후 성과):**
  - `CostAttribution`, `TradeStatistics`, `analyze_trades`([trades.py](../src/cryptoquanttrading/core/analytics/trades.py)) 구현.
  - `CompletedTrade`, `OpenPositionValuation`, `Fill`과 `SpotWalletLedger` 항등식 일치를 강제한 후 승률·평균 손익·손익비·기대손익·Profit Factor 및 `net` / `gross_of_fees` / `gross_before_all_costs` 귀속을 검증([test_analytics_trades.py](../tests/test_analytics_trades.py)).
- **P5-D (JSON/CSV 보고서 · 비용·슬리피지 스트레스 시나리오 · CLI):**
  - `METRIC_DEFINITIONS`, `CostScenarioSpec`, `CostStressScenarioResult`, `PerformanceReport`, `build_performance_report`, `run_cost_stress_report`([reports.py](../src/cryptoquanttrading/core/analytics/reports.py)), 스냅샷 보고서 서비스([analytics.py](../src/cryptoquanttrading/data/analytics.py)), `cqt report` CLI([cli.py](../src/cryptoquanttrading/cli.py)) 구현.
  - 무비용 기준선(`0/0 bps`) 및 다단계 수수료·슬리피지 스트레스 재실행, 공식 정의·비용 가정이 동봉된 JSON 및 `summary.csv`/`equity.csv`/`trades.csv`/`stress.csv` 생성 검증([test_analytics_reports.py](../tests/test_analytics_reports.py)).
- **P5-E (예측 방향 정확도 · Brier Score · 확률 보정 · 기권율 · 기준선 평가):**
  - `ForecastOutcome`, `CalibrationBin`, `BaselineComparison`, `ForecastEvaluationReport`, `resolve_forecast_outcome`, `evaluate_forecasts`([forecasts.py](../src/cryptoquanttrading/core/analytics/forecasts.py)) 구현.
  - `portfolio_return_and_risk`와 분리된 `forecast_accuracy_and_calibration` 성적표, `WAIT`/`NO_TRADE` 기권율, 다중 클래스 Brier Score, ECE 보정 빈, `uniform_random` & 인과적 `causal_expanding_prior` 기준선 비교, `strict_replay_only` 미확인 증거 제외, `expires_at`/`evaluation_as_of`/`LiveMarketClock` 미래 레이블 차단 검증([test_analytics_forecasts.py](../tests/test_analytics_forecasts.py)).

## 2. 검증 결과 (`v0.5.0`)

| 항목 | 실행 명령 | 결과 | 비고 |
|---|---|---|---|
| editable 설치 & 정합성 | `pip install -e ".[dev]"` / `pip check` | 통과 | `cryptoquanttrading==0.5.0`, `No broken requirements found.` |
| 바이트코드 컴파일 | `python -m compileall -q src` | 통과 | 오류 없음 |
| 전체 자동 테스트 | `CQT_REQUIRE_STORAGE_DEPS=1 python -m pytest -q` | **155 passed, 0 failed, 0 skipped** | Phase 0–5 전체 + 신규 분석/예측 테스트 18건 |
| 정적 분석 | `ruff check .` | 통과 | `All checks passed!` |
| CLI / 버전 / 상태 | `cqt version`, `cqt doctor --json`, `cqt report ... --json` | 통과 | `version: "0.5.0"`, `phase: 5`, `live_trading_enabled: false` |
| 원격 GitHub Actions CI | PR #5 (Ubuntu/Windows × 3.12/3.13) | PR 푸시 후 확인 | 커밋 후 원격 CI 매트릭스 실행 예정 |

## 3. 제한사항 및 Phase 6 전제 조건

- **단일 전략·단일 현물 평가 범위:** 다중 전략 비교, 제한된 Grid Search, Walk-Forward/Holdout 검증, `EvidenceLedger`, `ScenarioPlanner`, `AIContextAnalyst` 어댑터는 Phase 6(`P6-A` ~ `P6-H`) 범위입니다.
- **소표본 통계 경고:** 거래 횟수 또는 평가 예측 표본이 최소 권고치보다 적을 경우 계산을 왜곡하지 않고 명시적 경고를 함께 기록합니다.
- **비실거래 원칙 유지:** `live_trading_enabled: false` 및 `simulation_only: True` 계약을 유지하며 실주문 기능은 포함되지 않습니다.
