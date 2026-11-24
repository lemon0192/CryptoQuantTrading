# ADR-0011: FastAPI + React/TypeScript 로컬 웹 워크스테이션 전환

- 상태: 승인됨 (`feat/web-ui`, 2026-11-24)
- 대체 대상: [ADR-0009](./0009-phase8-pyside6-qml-research-ui.md)
- 관련 문서: [ARCHITECTURE.md](../ARCHITECTURE.md), [USER_GUIDE.md](../USER_GUIDE.md)

## 배경

Phase 8에서 도입한 PySide6/QML 데스크톱 UI는 Qt 플랫폼 플러그인·오프스크린 그래픽 라이브러리 의존성과 Windows/Linux 간 QML 렌더링 환경 차이, 그리고 UI 코드 유지보수 비용이 컸다. 반면 기존의 헤드리스 ViewModel 계층(`ui/*_vm.py`), `chart_viewport.py`, `workers.py`, `settings.py`는 이미 Qt 비의존 순수 Python 계층으로 잘 분리되어 있었다.

전환 시 다음 아키텍처 불변식을 훼손하지 않으면서 웹 브라우저 기반 로컬 워크스테이션으로 이행해야 했다.

1. **`core/` AST 순수성 보존:** 핵심 백테스트·전략·리스크·리서치 코드는 `fastapi`, `starlette`, `uvicorn`, `websockets`를 포함한 모든 웹/UI 프레임워크를 import해서는 안 된다.
2. **실거래 원천 차단 유지:** `live_trading_enabled: false`, `simulation_only: true` 및 실주문 엔드포인트·버튼·실거래 키 입력 부재를 API와 React UI 모두에서 유지한다.
3. **로컬 전용 보안 경계:** 브라우저로 UI를 제공하더라도 외부 네트워크 노출, DNS 리바인딩, Cross-Site WebSocket 연결, 또는 LLM API 키 평문 노출을 허용해서는 안 된다.
4. **기존 6+1 연구 워크플로 동등성:** 데이터 카탈로그, 백테스트, 차트·비교, 리서치, 블라인드 리플레이, 모의투자·리스크 6개 탭과 별도 모드의 매크로 콕핏 및 한국어 UX를 그대로 제공한다.

## 결정

1. **백엔드 웹 어댑터 계층 (`src/cryptoquanttrading/web/`) 신설**
   - `app.py`, `routes.py`, `state.py`, `tasks.py`, `schemas.py`, `server.py`로 FastAPI REST/WebSocket 계층을 구성한다.
   - 기존 `ui/*_vm.py`와 `ui/workers.py`(`BackgroundTaskRunner`, `CancellationToken`), `ui/chart_viewport.py`를 그대로 재사용해 도메인/엔진 동작 동등성을 유지한다.
   - `server.py`는 `127.0.0.1`에만 바인딩하고, 미들웨어로 허용된 로컬 `Host` 헤더(`127.0.0.1`, `localhost`, `testserver`)와 WebSocket `Origin`만 허용한다.
   - `GET /api/cockpit` 등 모든 조회 응답에서 LLM API 키 평문을 제거하고 `has_key`, `masked_key`, `secret_source`만 직렬화한다(쓰기 전용 입력).
2. **프론트엔드 SPA (`web/`) 신설 및 빌드 산출물 분리**
   - React 19 + TypeScript + Vite + TanStack Query + Zustand + `lightweight-charts`로 6개 작업 탭, 매크로 콕핏, 접근성 설정 모달(4종 테마·글꼴 배율·고대비·모션 축소), 한국어 라벨/단축키를 구현한다.
   - 빌드 산출물은 `src/cryptoquanttrading/web/static/`에 출력해 패키지 및 wheel 리소스(`verify_packaged_web_resources()`)로 서빙하되, Git 저장소에서는 제외(`.gitignore`)하고 CI·패키징 단계에서 `npm run build`로 생성한다.
3. **CLI 통합 및 PySide6/QML 제거**
   - `cqt ui`는 로컬 FastAPI/Uvicorn 서버를 기동해 브라우저를 열거나 `--smoke`로 기동·헬스/앱 엔드포인트 검사를 수행한다.
   - `cqt doctor --json`은 `web_ui_available`과 `web_static_built`를 보고하며, `PySide6-Essentials` 선택 의존성과 `ui/qml/`, `ui/bridge.py`, `ui/chart_scenegraph.py`를 제거한다.
   - `release/integrity_audit.py`의 금지 목록에 `fastapi`, `starlette`, `uvicorn`, `websockets`를 포함해 `core/` 순수성을 지속 검증한다.

## 결과

- `core/` AST 순수성 위반 0건, `live_trading_enabled: false` 및 로컬 `127.0.0.1` 바인딩/비밀값 마스킹 불변식이 백엔드·프론트엔드 자동화 테스트로 검증된다.
- CI에서 무거운 Qt 오프스크린 시스템 패키지 설치 없이 Python(`pytest`, `ruff`, `cqt ui --smoke`)과 Web(`vitest`, `vite build`, `playwright`) 전체 회귀를 실행할 수 있다.
- 실행 이력과 블라인드 리플레이 진행 상태는 기존과 동일하게 서버 프로세스 재시작 시 초기화되는 일시 상태로 유지되며, 영속 데이터(스냅샷·SQLite 원장·UI 설정·보호 저장된 LLM 키)는 변경 없이 보존된다.
