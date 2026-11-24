# ADR-0009: Phase 8 PySide6/QML 윈도우 연구 UI & GPU 차트/성능 격리 아키텍처

- 상태: 대체됨 (Superseded by [ADR-0011](./0011-web-ui-fastapi-react.md); Phase 8 `v0.8.0`에서 승인되었으나 웹 워크스테이션 전환으로 PySide6/QML 계층은 제거됨)
- 날짜: 2026-11-13
- 관련 문서: [ARCHITECTURE.md](../ARCHITECTURE.md), [BACKTEST_SPEC.md](../BACKTEST_SPEC.md), [0008-phase7-blind-replay-and-paper-trading.md](./0008-phase7-blind-replay-and-paper-trading.md)

## 배경

Phase 0–7의 코어 엔진(`core/`, `storage/`, `data/`)을 PySide6/QML 기반 Windows 연구 워크스테이션 UI로 통합하면서 Python GUI 특유의 렌더링 버벅임, 메인 스레드 블로킹, 그리고 시각적 미래 정보 누출을 구조적으로 방지해야 한다.

1. **Python GUI 스레드 블로킹 위험:** 데이터 수집·스냅샷 생성·백테스트·분석 계산을 Qt GUI 스레드에서 직접 실행하면 창이 멈추거나 응답 없음이 발생한다.
2. **대량 봉/체결 렌더링 병목:** 수만 개의 캔들과 에쿼티 포인트를 Python `QPainter` 또는 QML `Canvas`로 매 프레임 다시 그리면 CPU 점유와 크로스헤어 이동 지연이 급증한다.
3. **블라인드 리플레이 시각적 미래 누출:** 미래 봉을 백그라운드에 남겨둔 채 축 범위(`axisMin`/`axisMax`)나 지표 캐시를 공유하면, 미래 급등을 Y축 스케일로 미리 엿볼 수 있다.
4. **모의 실행 전용 안전 경계:** UI 계층에서도 실거래 API 키 입력·실주문 버튼·자동 주문 경로가 절대 노출되어서는 안 된다.

## 결정

1. **의존성 & 패키지 분리 (`pyproject.toml`, `ui/`):**
   - `[project.optional-dependencies] ui = ["PySide6-Essentials>=6.8,<7"]`로 선택 의존성을 유지해 헤드리스 CLI 환경과 데스크톱 UI를 깔끔히 분리한다.
   - `ui/` 패키지는 `core/`가 의존할 수 없는 상위 표현·워커 계층으로 배치해 `core/` AST 순수성 경계를 100% 보존한다.
2. **워커 스레드 격리 & 협력적 취소 (`ui.workers`, `ui.bridge`):**
   - `BackgroundTaskRunner`와 `CancellationToken`으로 수집·스냅샷·백테스트·AI 분석·리포트 내보내기를 백그라운드 워커 스레드에서 실행하고, `Qt.QueuedConnection` 시그널 브리지(`_WorkerDispatcher`)로만 GUI 상태를 갱신한다.
3. **뷰포트 윈도윙 + GPU Qt SceneGraph 차트 (`ui.chart_viewport`, `ui.chart_scenegraph`):**
   - 보이는 바 범위만 슬라이싱한 뒤 `downsample_ohlc`(극값 보존) 및 `downsample_lttb`로 렌더링 버퍼를 제한한다.
   - `FinancialPlotItem(QQuickItem)`이 `QSGGeometryNode`(`DrawTriangles` + `QSGFlatColorMaterial`) 정점 버퍼를 한 번 업로드해 GPU에서 직접 그리며, Python 참조 유지(`_sg_children`)로 Shiboken 수명을 안전하게 보호한다.
   - 마우스 호버 크로스헤어는 QML 경량 오버레이(`lookupAtX`)로 분리해 정점 버퍼 재빌드 없이 즉각 반응한다.
4. **전용 6개 연구 워크스페이스 탭 (`ui/qml/Main.qml` 및 하위 뷰):**
   - `DataCatalogView`(스냅샷/품질/증분수집), `BacktestView`(증분 백테스트·원장 패리티·취소), `ChartsView`(GPU 캔들/에쿼티/낙폭·비교 불일치 경고), `ResearchView`(실험 해시 원장·출처/루머 격리·시나리오/리비전 체인·JSON/CSV 내보내기), `BlindReplayView`(`ObservationGate` 기반 `visible_until` 축 격리·잠금 전 공개 차단·사후 봉인), `PaperRiskView`(SQLite 재시작 복구·코디네이터 모드 전환·`RiskGate` 차단/비상정지·장애 폴백 모니터링)를 제공한다.

## 결과

- `live_trading_enabled: false`, `liveOrderControlsPresent: false`, `simulation_only: true` 불변식이 전 UI 컨트롤러 및 QML 화면에서 유지된다.
- 오프스크린 CI(`QT_QPA_PLATFORM=offscreen`, `CQT_REQUIRE_UI_DEPS=1`) 환경에서 QML 로드 경고 0건 및 전 단위·통합 회귀 테스트 통과로 동작을 자동 검증할 수 있다.
