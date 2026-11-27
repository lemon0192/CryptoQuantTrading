# CryptoQuantTrading

## 이 앱
- 목적: 실거래 주문이 원천 차단(`live_trading_enabled: false`)된 로컬 전용 암호화폐 퀀트 연구·백테스트·모의투자 웹 워크스테이션.
- 화면 구성: 첫 화면인 `통합 대시보드`(연구 현황·다음 추천 단계 요약), 6개 작업 탭(`① 데이터 준비`, `② 전략 테스트`, `③ 차트 · 비교`, `④ AI 리서치`, `⑤ 실전 예측 훈련`, `⑥ 모의투자 · 안전장치`), 별도 전환 모드의 `매크로 콕핏`, 상단 공유 스냅샷 선택·안전장치 상태 표시 및 화면·접근성 설정 모달.
- 저장 데이터: 스냅샷/시세 카탈로그(`catalog.sqlite3`, Parquet), 모의투자 원장·위험 게이트(`paper_trading.sqlite3`), 리서치 근거·실험(`research_ledger.sqlite3`), UI 설정(`ui_settings.json`), 보호 저장 LLM 설정(`llm_provider_config.json`, `.llm_secret.dpapi`). 백테스트 실행 목록과 블라인드 리플레이 진행 상태는 프로세스 재시작 시 초기화되는 일시 상태.
- 핵심 결정: PySide6/QML을 제거하고 `127.0.0.1` 전용 FastAPI + React/TypeScript 웹 UI로 전환. `core/`는 UI/웹/DB/네트워크를 import하지 않으며, LLM API 키는 쓰기 전용으로 받고 응답에는 마스킹만 노출. 프론트엔드 빌드 산출물은 커밋하지 않고 CI·패키징에서 생성. 초보자도 이해하기 쉬운 한국어 안내·용어 도우미와 차트·매크로 3탭 구조를 유지.
