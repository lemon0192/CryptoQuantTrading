# 웹 UI 전환 계획 — `feat/web-ui`

읽은 것: `docs/ARCHITECTURE.md`, ADR-0009, `ui/bridge.py`(1,870줄, 컨트롤러 7개), `ui/*_vm.py` 7개, `workers.py`, `strategy_forms.py`, `settings.py`, `design_system.py`, `release/integrity_audit.py`, `cli.py`의 `ui` 명령, CI.

## 읽다가 확인한 점 (계획에 반영함)
1. **매크로 콕핏이 7번째 화면으로 있습니다.** (`MacroCockpitController`, `macro_vm.py`, `cockpitMode` 토글) 요청하신 6개 탭에는 없지만, 4단계에서 QML을 지우면 이 기능도 함께 사라집니다. → **아래 결정 A**
2. `configureLlm(..., llm_secret)`이 LLM API 키를 UI에서 받습니다. 웹에서는 **쓰기 전용**으로 둡니다. 받기만 하고, 응답에는 `masked_summary()`만 돌려주며, 어떤 GET 응답에도 키를 담지 않습니다. 테스트로 막습니다.
3. `exportLatestReports(output_dir)`는 로컬 경로를 받습니다. 브라우저에서 임의 경로를 받으면 위험하므로 `data_dir/reports/` 아래에만 쓰고, 다운로드는 파일명 허용 목록으로만 합니다(경로 조작 차단).
4. `integrity_audit`의 core 금지 목록에 웹 프레임워크가 없습니다. → `fastapi`, `starlette`, `uvicorn`, `websockets`를 추가합니다. 주문 엔드포인트 문자열 검사는 `src/` 전체에 이미 적용되므로 `web/`도 자동으로 검사됩니다.
5. `integrity_audit`이 `ui.settings.UISettings`를 import합니다. 그래서 4단계에서도 **순수 Python 모듈은 남기고**(`*_vm.py`, `chart_viewport.py`, `strategy_forms.py`, `settings.py`, `design_system.py`, `workers.py`) Qt 전용인 `bridge.py`, `chart_scenegraph.py`, `qml/`만 지웁니다.
6. 상태(최근 백테스트, 실행 이력, 선택한 실험, 리플레이 세션, 선택 스냅샷)는 지금 Qt 컨트롤러 안에 있습니다. 이 상태를 Qt 없는 `web/state.py`(`WebSession`, 프로세스당 1개, 단일 사용자)로 옮깁니다. bridge와 겹치는 코드는 4단계에서 bridge를 지우면서 정리합니다.

## 백엔드 구조 (`src/cryptoquanttrading/web/`)
- `app.py` `create_app(config)`, `state.py` `WebSession`, `tasks.py` `TaskManager`(`BackgroundTaskRunner`·`CancellationToken`을 감싸 asyncio 큐로 진행률 전달), `schemas.py`(pydantic), `errors.py`, `routers/{app,catalog,backtest,charts,research,blind,paper,cockpit}.py`, `server.py`, `smoke.py`, `static/`(빌드 결과)
- 오류 처리: `ValidationError`는 400, `StorageError`는 409/500, `SimulationError`는 409로 변환합니다. 본문은 `{message, detail, recoverable}` 한국어 문구이며, bridge의 `reportError` 문구를 재사용합니다.
- 바인딩은 `127.0.0.1`로 고정합니다(다른 주소는 거부). DNS 리바인딩 방지를 위해 Host 헤더를 `127.0.0.1`·`localhost`만 허용하고, 정적 파일과 API를 같은 출처에서 서빙해 CORS를 열지 않습니다.
- 의존성: `web = ["fastapi>=0.115,<1", "uvicorn>=0.32,<1"]`, `dev`에 `httpx`를 추가합니다.

## 엔드포인트 목록 (모두 `/api`)
**공통**
- `GET /health`: 버전, `live_trading_enabled:false`, `simulation_only:true`
- `GET /app`: 모의 전용 배너 문구, 탭 6개(id·순번 배지·라벨·단축키·설명), 단축키 안내, 데이터 폴더 경로
- `GET|PUT /settings`: 테마(다크/라이트), 고대비, 글꼴 배율(MIN~MAX 범위 검증), 모션 줄이기, 사이드바 접힘. `UISettingsStore`에 저장합니다.
- `GET|PUT /selection`: 공유 선택 스냅샷과 활성 탭(`navigateWithSnapshot` 대체)
- `GET /tasks/{id}`, `POST /tasks/{id}/cancel`, `WS /ws/tasks`: 진행률·완료·실패·취소 이벤트를 보내고, 클라이언트는 `{"type":"cancel","task_id"}`를 보낼 수 있습니다.

**① 데이터**
- `GET /catalog/snapshots`: 목록과 드롭다운 선택지(`display_label` 포함)
- `GET /catalog/preset-range?days=`
- `POST /catalog/quality` → 작업. 품질 점검
- `POST /catalog/collect` → 작업. Bybit 공개 시세 GET만 사용하고 스냅샷을 생성
- `GET /catalog/snapshots/{id}/preview?limit=20`: 품질 요약과 미리보기 행
- `POST /catalog/sample-snapshot`: "샘플 데이터로 바로 시작"

**② 백테스트**
- `GET /backtest/strategies`: 전략 목록과 전략별 입력 폼(`strategy_form_rows`)
- `POST /backtest/parameters-preview`: 폼 값 검증과 파라미터 텍스트
- `POST /backtest/runs` → 작업. 폼 값 또는 파라미터 텍스트, 자본·수수료·슬리피지·최대비중·스트레스
- `GET /backtest/runs`: 실행 이력
- `GET /backtest/runs/{run_id}`: KPI와 매매 내역
- 취소는 공통 작업 취소로 합니다.

**③ 차트·비교**
- `GET /charts/runs/{run_id}`: 캔들, 체결 타점, 자산 곡선, 낙폭, KPI 문구. 서버에서 `downsample_ohlc`/`lttb`로 점 수를 제한합니다.
- `GET /charts/comparison?run_ids=`: 비교 행과 공정성 경고
- 이동·확대(`panBars`·`zoomFactor`·`resetZoom`)는 lightweight-charts가 브라우저에서 처리하므로 API를 만들지 않습니다.

**④ AI 리서치**
- `GET /research/experiments`, `GET /research/experiments/{id}`
- `POST /research/experiments`: 최근 또는 지정한 실행을 보관
- `GET /research/evidence`: 사실과 루머를 분리해 반환
- `POST /research/evidence`: 빠른 입력과 상세 입력 겸용
- `POST /research/scenarios` → 작업
- `GET /research/state`: 시나리오 3종, 수정 이력, 분석 상태, 활성 예측, 추천 ID·이름
- `POST /research/forecasts/active/revisions`
- `POST /research/exports`, `GET /research/exports/{file}`: JSON·CSV 다운로드

**⑤ 블라인드 리플레이**
- `POST /blind/sessions`
- `GET /blind/session`: 단계, 가린 차트, SMA, 예측 목록, 성적표
- `POST /blind/predictions`: 잠금
- `POST /blind/reveal`: 1봉 공개
- 응답에는 `visible_until` 이전 봉만 담고, Y축 범위도 보이는 봉으로만 계산합니다. 테스트로 "응답 전체에 미래 시각이 없음"과 "잠금 전 공개 거부"를 확인합니다.

**⑥ 모의투자·안전**
- `GET /paper/state`: 가상 지갑, 상태, 판단 이력, 차단 기록, 모드 카드 3종, 비상정지, `live_order_controls_present:false`
- `PUT /paper/mode`
- `POST /paper/emergency-stop`, `POST /paper/emergency-stop/clear`
- `POST /paper/step` → 작업
- `POST /paper/outage-simulation`

**⑦ 매크로 콕핏** (결정 A에서 '이식'을 고를 때만)
- `GET /cockpit`, `PUT /cockpit/context`·`feed-filter`·`weights`·`auto-weight`
- `POST /cockpit/feeds/refresh`·`candles/fetch`·`intel`·`copilot`·`verdict/recompute`·`apply-weight`·`step-bar`·`emergency-toggle`
- `PUT /cockpit/llm-config`: 키는 쓰기 전용, 응답은 마스킹만

주문 전송, 실거래 전환, 거래소 키 입력 엔드포인트는 만들지 않습니다. 라우트 목록 전체에 `order`·`live` 경로가 없음을 테스트로 고정합니다.

## 단계 (단계마다 `pytest -q`와 `ruff check src tests`를 통과시키고 커밋)
0. 브랜치 생성, 현재 기준선 테스트 확인
1. **백엔드 API 계층**: 위 라우터 전부, `WebSession`, 작업·WS, 오류 변환, 127.0.0.1 강제, audit 금지 목록 확장. 테스트는 `tests/test_web_*.py`(TestClient·WS, 샘플 스냅샷 → 백테스트 → 차트 → 리서치 → 블라인드 → 모의투자 전체 흐름, 취소, 비밀값 비노출, 미래 봉 차단)
2. **프론트엔드 틀** (`web/`)
   - Vite + React + TS, react-router(탭 순서 그대로 6개 경로)
   - 상태: TanStack Query(서버 데이터) + Zustand(선택 스냅샷·작업·설정)
   - 타입: OpenAPI에서 생성한 API 클라이언트와 WS 훅
   - CSS 변수 토큰(다크 기본·라이트·고대비), 글꼴 배율, `prefers-reduced-motion`과 설정 연동
   - 숫자는 고정폭 글꼴(`tabular-nums`)로 표시. 글꼴은 오프라인용으로 번들에 포함
   - 상단에 "모의 전용 · 실거래 비활성" 배너, 로딩·오류 배너, 작업 진행 바와 취소 버튼
   - 빌드 결과는 `web/static`에 넣습니다.
3. **탭 이식** (탭마다 커밋): 데이터 → 백테스트 → 차트 → 리서치 → 블라인드 → 모의투자 (→ 콕핏). 탭마다 Vitest(폼 검증·포맷터)와 Playwright e2e(임시 데이터 폴더와 샘플 스냅샷을 쓰는 실제 백엔드), 빈 상태 안내와 "다음 단계" 버튼을 넣습니다.
4. **정리**
   - `bridge.py`, `chart_scenegraph.py`, `qml/`, `ui` extra, Qt 테스트를 삭제합니다(순수 VM 테스트는 유지).
   - `cqt ui`는 서버를 실행하고 브라우저를 엽니다. `cqt ui --smoke`는 임의 포트로 띄워 health·index·샘플 흐름을 확인한 뒤 종료합니다.
   - CI: Qt 라이브러리를 빼고 Node 22를 추가합니다(npm ci → vitest → build → playwright → pytest).
   - 문서: USER_GUIDE, ARCHITECTURE를 갱신하고, ADR-0011(0009를 대체)을 씁니다.

## 정해 주실 것
- **A. 매크로 콕핏**: (추천) 6개 탭 뒤에 별도 모드로 이식 / 이번 전환에서 제외(4단계에서 기능 삭제)
- **B. 빌드된 프론트엔드**: (추천) 저장소에는 넣지 않고 CI와 패키징에서 빌드합니다. 이 경우 직접 설치할 때 Node가 한 번 필요하고, 빌드가 없으면 `cqt ui`가 한국어로 안내합니다. 다른 방법은 빌드 결과를 커밋하는 것으로, Node 없이 바로 실행되지만 diff가 커집니다.
- **C. 상태 보존**: 지금처럼 서버를 다시 켜면 실행 이력과 리플레이 세션이 사라집니다(스냅샷·실험·모의지갑은 기존대로 디스크에 남음). 이번에는 이 동작을 그대로 유지하려고 합니다.

## 작업 환경
이 작업 공간에 있는 저장소 사본(`main`과 같은 상태)에서 작업합니다. f:\QuantTrading에는 GitHub로 브랜치를 올린 뒤 받아 가시면 됩니다(푸시할 때 GitHub 연결이 필요합니다). 작업하는 동안 웹 화면은 오른쪽 미리보기에서도 볼 수 있게 띄우겠습니다.
