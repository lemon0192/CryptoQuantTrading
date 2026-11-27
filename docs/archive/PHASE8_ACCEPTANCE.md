# Phase 8 검수 기록 (v0.8.0 — PySide6/QML 연구 워크스테이션 UI)

> **기준 날짜:** 2026-11-13  
> **대상 버전:** `0.8.0`  
> **관련 ADR:** [ADR-0009](./decisions/0009-phase8-pyside6-qml-research-ui.md)

## 1. 구현 범위 (`P8-A` ~ `P8-G`)

- **P8-A (UI 패키지 기반·워커 격리·접근성 & 스모크 엔트리포인트):**
  - [design_system.py](../src/cryptoquanttrading/ui/design_system.py), [settings.py](../src/cryptoquanttrading/ui/settings.py), [workers.py](../src/cryptoquanttrading/ui/workers.py), [bridge.py](../src/cryptoquanttrading/ui/bridge.py), [Main.qml](../src/cryptoquanttrading/ui/qml/Main.qml), [StateBanner.qml](../src/cryptoquanttrading/ui/qml/StateBanner.qml), [cli.py](../src/cryptoquanttrading/cli.py) (`cqt ui --smoke`) 구현.
  - Dark Slate / High Contrast 테마 전환, 글꼴 배율(`0.85~1.5`), 모션 축소 옵션, 6개 워크스페이스 탭 전환 단축키, `BackgroundTaskRunner` + `CancellationToken` 비동기 스레드 격리 및 오프스크린 QML 로딩 검증([test_ui_foundation.py](../tests/test_ui_foundation.py)).
- **P8-B (데이터 카탈로그 & 스냅샷 탐색기 UI):**
  - [catalog_vm.py](../src/cryptoquanttrading/ui/catalog_vm.py), [DataCatalogView.qml](../src/cryptoquanttrading/ui/qml/DataCatalogView.qml) 구현.
  - CLI와 동일한 스냅샷 목록·SHA256 검증·결측/지연/중복 품질 점검 및 비동기 읽기 전용 수집/스냅샷 생성 검증([test_ui_catalog.py](../tests/test_ui_catalog.py)).
- **P8-C (백테스트 실행기·성과 원장 패리티 & 고정밀 Decimal 버그 수정):**
  - [backtest_vm.py](../src/cryptoquanttrading/ui/backtest_vm.py), [BacktestView.qml](../src/cryptoquanttrading/ui/qml/BacktestView.qml), [common.py](../src/cryptoquanttrading/core/analytics/common.py) 구현 및 수정.
  - `run_snapshot_backtest`·`run_snapshot_report`와의 수치/체결 패리티, 중도 취소 시 카탈로그 무결성 보존, 단기 봉 연환산 수익률 정밀도 컨텍스트 수정 검증([test_ui_backtest.py](../tests/test_ui_backtest.py)).
- **P8-D (뷰포트 윈도윙·LTTB/OHLC 다운샘플링 & GPU Qt SceneGraph 차트):**
  - [chart_viewport.py](../src/cryptoquanttrading/ui/chart_viewport.py), [chart_scenegraph.py](../src/cryptoquanttrading/ui/chart_scenegraph.py), [ChartsView.qml](../src/cryptoquanttrading/ui/qml/ChartsView.qml) 구현.
  - 극값 보존 `downsample_ohlc` / `downsample_lttb`, `QSGGeometryNode`(`DrawTriangles`) 기반 GPU `FinancialPlotItem`(캔들/에쿼티/낙폭), 정점 재빌드 없는 `lookupAtX` 호버 크로스헤어, 다중 실행 조건 불일치 경고 검증([test_ui_charts.py](../tests/test_ui_charts.py)).
- **P8-E (연구 실험 원장·근거 분류·시나리오/리비전 & 보고서 내보내기):**
  - [research_vm.py](../src/cryptoquanttrading/ui/research_vm.py), [ResearchView.qml](../src/cryptoquanttrading/ui/qml/ResearchView.qml) 구현.
  - `ResearchStore` 실험 아카이빙·조회, `VERIFIED_FACT` vs `UNCONFIRMED_RUMOR`/미래 데이터 배지 분리, AI 장애 시 안전 `WAIT` 기권, 불변 `ForecastRevisionLog` 이력 및 JSON/CSV 내보내기 검증([test_ui_research.py](../tests/test_ui_research.py)).
- **P8-F (블라인드 리플레이 & 시각적 미래 누출 차단):**
  - [blind_replay_vm.py](../src/cryptoquanttrading/ui/blind_replay_vm.py), [BlindReplayView.qml](../src/cryptoquanttrading/ui/qml/BlindReplayView.qml) 구현.
  - `ObservationGate` 시점(`visible_until`) 기준 차트 프레임 및 `FinancialPlotItem` 축 범위(`axisMin`/`axisMax`) 격리, 미래 1000배 급등 시에도 화면·축·SMA 불변성 확인, 예측 사전 잠금 전 공개 차단 및 사후 봉인 검증([test_ui_blind_replay.py](../tests/test_ui_blind_replay.py)).
- **P8-G (모의 투자·AI 코디네이터·`RiskGate` & 장애 모니터링):**
  - [paper_vm.py](../src/cryptoquanttrading/ui/paper_vm.py), [PaperRiskView.qml](../src/cryptoquanttrading/ui/qml/PaperRiskView.qml) 구현.
  - SQLite `PaperStore` 체크포인트 재시작 복원, 코디네이터 모드 전환 시 이력 보존, 지연/프롬프트 인젝션/AI 타임아웃/정책 우회/비상정지 안전 `WAIT` 폴백 및 실주문 UI 부재 검증([test_ui_paper_risk.py](../tests/test_ui_paper_risk.py)).

## 2. 검증 결과 (`v0.8.0`)

| 항목 | 실행 명령 | 결과 | 비고 |
|---|---|---|---|
| 패키지 메타데이터 설치 & 정합성 | `.\.venv\Scripts\python.exe -m pip install -e ".[dev,ui]" --no-deps` / `pip check` | 통과 | `cryptoquanttrading==0.8.0`, `No broken requirements found.` |
| 바이트코드 컴파일 | `.\.venv\Scripts\python.exe -m compileall -q src` | 통과 | 오류 없음 |
| 전체 자동 테스트 | `$env:CQT_REQUIRE_STORAGE_DEPS="1"; $env:CQT_REQUIRE_UI_DEPS="1"; $env:QT_QPA_PLATFORM="offscreen"; .\.venv\Scripts\python.exe -m pytest -q` | **214 passed, 0 failed, 0 skipped** | Phase 0–7 전체 + Phase 8 신규 UI/QML/SceneGraph/안티리크 테스트(`P8-A` ~ `P8-G`) 포함 |
| 정적 분석 | `.\.venv\Scripts\python.exe -m ruff check .` | 통과 | `All checks passed!` |
| CLI / UI 스모크 | `.\.venv\Scripts\cqt.exe version`, `.\.venv\Scripts\cqt.exe doctor --json`, `.\.venv\Scripts\cqt.exe ui --smoke` | 통과 | `version: "0.8.0"`, `phase: 8`, `pyside6_available: true`, `live_trading_enabled: false`, `CQT_UI_SMOKE_EXIT=0` |
| 원격 GitHub Actions CI | PR #8 (Ubuntu/Windows × Python 3.12/3.13, `QT_QPA_PLATFORM=offscreen` + `CQT_REQUIRE_UI_DEPS=1`) | PR 푸시 후 확인 | 푸시 후 4/4 매트릭스 통과 검증 예정 |

## 3. 제한사항 및 Phase 9 전제 조건

- **모의 실행 전용 경계:** `live_trading_enabled: false`, `liveOrderControlsPresent: false`, `simulation_only: true` 계약이 전 UI 컨트롤러 및 QML 화면에 적용되어 있으며 실계좌 주문 기능은 포함되지 않습니다.
- **Phase 9 범위:** 전체 회귀·대량 봉 부하 검증, Windows 패키징 및 깨끗한 환경 설치·재현 검수는 Phase 9에서 수행합니다.
