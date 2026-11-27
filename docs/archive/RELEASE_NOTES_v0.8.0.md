# CryptoQuantTrading v0.8.0 — Phase 8 PySide6/QML 데스크톱 연구 워크스테이션 UI

## 주요 구현 내역

- **P8-A UI 기반·스레드 격리·접근성 (`ui.design_system`, `ui.settings`, `ui.workers`, `ui.bridge`, `cqt ui --smoke`):**
  - 6개 워크스페이스 탭 셸(`Main.qml`), Dark Slate / High Contrast 테마, 글꼴 배율(`0.85~1.5`), 모션 축소 옵션, 키보드 단축키, JSON UI 설정 영속화를 구현했습니다.
  - `BackgroundTaskRunner` + `CancellationToken` + Qt 시그널 브리지로 무거운 연산을 워커 스레드로 격리하고 `StateBanner.qml` 상태 배너를 연동했습니다.
- **P8-B 데이터 카탈로그 & 스냅샷 탐색기 (`ui.catalog_vm`, `DataCatalogView.qml`):**
  - CLI와 동일한 스냅샷 SHA256 검증, 결측/지연/중복 품질 점검, 읽기 전용 수집/스냅샷 생성 워크플로를 비동기 UI로 제공합니다.
- **P8-C 백테스트 실행기 & 원장 패리티 (`ui.backtest_vm`, `BacktestView.qml`):**
  - `run_snapshot_backtest` 및 `run_snapshot_report`와 bit-for-bit 일치하는 성과 지표/체결 이력 실행 및 중도 취소 무결성을 검증했습니다. (`core.analytics.common._trim_trailing_zeros` 고정밀 컨텍스트 버그 수정 포함)
- **P8-D GPU SceneGraph 차트 & 다중 전략 비교 (`ui.chart_viewport`, `ui.chart_scenegraph`, `ChartsView.qml`):**
  - 뷰포트 윈도윙, 극값 보존 `downsample_ohlc` / `downsample_lttb`, `QSGGeometryNode` GPU `FinancialPlotItem`(캔들/에쿼티/낙폭) 및 비재빌드 호버 크로스헤어(`lookupAtX`), 다중 실행 조건 불일치 경고를 구현했습니다.
- **P8-E 연구 실험·근거 원장·시나리오·리비전 체인 & 내보내기 (`ui.research_vm`, `ResearchView.qml`):**
  - `ResearchStore` 재현 가능 실험 보관·조회, `VERIFIED_FACT` vs `UNCONFIRMED_RUMOR`/미래 데이터 배지 분리, 불변 `ForecastRevisionLog` 이력 및 JSON/CSV 일괄 내보내기를 제공합니다.
- **P8-F 블라인드 리플레이 & 시각적 미래 누출 차단 (`ui.blind_replay_vm`, `BlindReplayView.qml`):**
  - `ObservationGate` 시점까지만 `ChartFrame`과 `FinancialPlotItem`을 공급해 미래 급등 데이터 존재 시에도 차트 축 범위(`axisMin`/`axisMax`) 및 지표(`SMA`) 누출이 0건이며, 예측 사전 잠금 전 다음 봉 공개 차단 및 사후 봉인을 강제합니다.
- **P8-G 모의 계좌·AI 코디네이터·`RiskGate` & 장애 모니터 (`ui.paper_vm`, `PaperRiskView.qml`):**
  - `PaperStore` 체크포인트 자동 복원, 코디네이터 모드 전환 시 이력 보존, 지연/프롬프트 인젝션/AI 타임아웃/정책 우회/비상정지 안전 `WAIT` 폴백 감사 로그, 실주문 UI 부재를 검증했습니다.

## 안전성 및 호환성

- `PySide6-Essentials>=6.8,<7`은 `[project.optional-dependencies] ui`로 분리되어 기존 헤드리스 CLI 전용 설치를 깨뜨리지 않습니다.
- `core/` AST 순수성 검사 및 전 계층 `live_trading_enabled: false`, `simulation_only: true` 안전 불변식을 그대로 유지합니다.
