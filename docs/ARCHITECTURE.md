# ARCHITECTURE — CryptoQuantTrading 설계 기준

## 1. 목표 및 경계

**모듈형 모놀리스** + **Ports/Adapters** 패턴을 유지합니다. 로컬 우선(Local-First) 연구 워크플로를 중심에 두며, `core/` 순수 도메인 계산과 `storage/`·`adapters/`·`web/`·`web` 프론트엔드의 경계를 명확히 분리합니다.

- **실거래 원천 차단:** 모든 계층에서 `live_trading_enabled: false`, `simulation_only: true` 불변식을 강제하며, 실계좌 주문 엔드포인트·실거래 키 저장·자동 실주문 기능은 포함하지 않습니다.
- **로컬 전용 웹 아키텍처:** 기존 PySide6/QML 데스크톱 브리지 대신 `127.0.0.1` 루프백 전용 FastAPI 서버(`cryptoquanttrading.web`)와 React/TypeScript SPA(`web/`)를 사용합니다(상세 근거: [ADR-0011](./decisions/0011-web-ui-fastapi-react.md)).

## 2. 모듈과 책임

| 모듈 | 책임 | 비책임 |
|---|---|---|
| `domain` | Market/Candle/Timeframe 및 프로토콜 | API 호출, DB 드라이버 |
| `config` | 환경 설정 검증, 기본 경로 | 암호/로그 업로드 |
| `logging_config` | 구조화 로그, 로테이션 | 전략 성과 계산 |
| `adapters/exchanges`, `adapters/macro`, `adapters/ai` | 공개 OHLCV/RSS/FRED 수집, Multi-LLM 호출 및 비밀키 보호 저장 | 실거래 주문, 전략 핵심 계산 |
| `storage` | 원시 데이터, 불변 Parquet 스냅샷, SQLite WAL 원장/카탈로그 | 매매 신호 결정 |
| `core/indicators`, `core/strategies`, `core/backtest`, `core/analytics`, `core/research`, `core/paper` | 인과적 지표, 전략 신호, T+1 가상 체결, 성과·리스크, 근거 원장, 블라인드 리플레이, RiskGate | 네트워크, DB, UI/웹 프레임워크 import (AST 검사 대상) |
| `ui` | 헤드리스 ViewModel(`catalog_vm`, `backtest_vm`, `research_vm`, `blind_replay_vm`, `paper_vm`, `macro_vm`), 차트 뷰포트 다운샘플링, 디자인/접근성 설정 | FastAPI/HTTP 라우팅, Qt/QML 의존 |
| `web` (Python) | FastAPI 앱, 로컬 Host/WebSocket 출처 검증, 비동기 작업 실행 및 취소, REST/WS 라우터, 정적 파일 서빙 | 핵심 백테스트/리스크 계산 |
| `web/` (React + TypeScript) | 6개 연구 탭 + 매크로 콕핏 SPA, Lightweight Charts 캔들/에쿼티/낙폭 차트, 접근성 테마·단축키 | 평문 시크릿 보관, 실거래 주문 UI |
| `release` | AST 불변식 감사, 크래시 복구, 오프라인 번들, 웹 정적 리소스 검증, SHA-256 매니페스트 | 런타임 매매 |

의존 방향: `React Web UI (web/) -> FastAPI (cryptoquanttrading.web) -> Headless ViewModels (ui/) -> Data/Storage Services -> Core / Domain Ports <- Adapters`.

`core/`에는 네트워크, 데이터베이스, GUI(PySide6/PyQt), 웹 프레임워크(`fastapi`, `starlette`, `uvicorn`, `websockets`)를 절대 import하지 않으며, `audit_codebase_invariants()` AST 감사로 이를 자동 검증합니다.

## 3. 실행 및 프로세스

- CLI(`cqt`)와 웹 UI(`cqt ui`)는 동일한 `ui/*_vm.py`와 `data/`·`storage/`·`core/` 서비스를 공유합니다.
- `cqt ui`는 `127.0.0.1` 루프백 인터페이스에만 Uvicorn/FastAPI 서버를 기동하고, 허용된 로컬 `Host` 헤더 및 WebSocket `Origin`만 수락합니다.
- 무거운 작업(수집·백테스트·AI 분석·리포트 내보내기)은 `BackgroundTaskRunner`와 `CancellationToken`을 통해 백그라운드 스레드에서 실행하고, `/api/ws/tasks` WebSocket과 `/api/tasks/{task_id}`로 진행률·취소·완료를 전달합니다.
- 실행 이력(`runs`)이나 블라인드 리플레이 진행 상태처럼 프로세스 메모리에 유지되는 일시 상태는 서버 재시작 시 초기화되며, 스냅샷·모의투자 지갑·리서치 원장·UI 설정은 기존 SQLite WAL / Parquet / JSON 파일에 영속화됩니다.

## 4. 코드·테스트 정책

- Python `>=3.12`, 3.12와 3.13 CI 매트릭스; 프론트엔드는 Node 22 LTS + TypeScript strict + Vite 빌드.
- 내부 시간 timezone-aware UTC. 가격/수량은 float 대신 `Decimal` 사용.
- 비밀키(LLM API 키)는 쓰기 전용 API로만 저장하고 모든 조회 응답에는 마스킹 상태(`has_key`, `masked_key`, `secret_source`)만 반환합니다.
- 검증 게이트: `pytest -q`, `ruff check src tests`, `npm test` (Vitest), `npm run build`, `npm run test:e2e` (Playwright 6+1 전체 플로우), `cqt ui --smoke`, `audit_codebase_invariants()`.
