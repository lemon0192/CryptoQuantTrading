# CryptoQuantTrading

## 이 앱
- 목적: 실거래 주문이 원천 차단(`live_trading_enabled: false`)된 로컬 전용 암호화폐 백악관 상황실(PDB) 통합 트레이딩 관제 웹 워크스테이션.
- 화면 구성: 4개 상황실 화면(`/` 집무실 브리핑 보드, `/surveillance` 제1·2본부 차트·이상 매매 감시실, `/intelligence` 제3·4·5본부 공직자 발언 해독·첩보 검증실, `/scenarios` 비서실장실 미래 3대 시나리오 작전판·참모 문답) + 상단 종목·시간단위 전환·일제 상황 갱신·화면 설정 모달.
- 저장 데이터: 상황실 상태·발언/첩보·참모 문답·브리핑 스냅샷(`situation_room.sqlite3` 내 `situation_brief_snapshots` 포함), UI 설정(`ui_settings.json`), 기존 퀀트 카탈로그/모의투자/리서치 원장(`catalog.sqlite3`, `paper_trading.sqlite3`, `research_ledger.sqlite3`), 보호 저장 LLM 설정(`llm_provider_config.json`, `.llm_secret.dpapi`).
- Phase 11 완료 내용: 병렬 RSS/Atom/FRED 수집·서킷 브레이커·ETag/If-Modified-Since 캐시·부정문 반영 분류·유사 기사 병합, 시세 출처/신선도·시드 극단단계 제한, 완성 봉 기준 폐기선 근접/돌파 감시, 첩보 등급별 반감기, 제5본부 판정 근거 토글, 다중 시간 단위 합의, 이전 보고 대비 변화 요약, AI 입력 캐시·빠른/추론 모델 분리·일일 한도 폴백.
- Phase 12 완료 내용: 다중 자산 종목 모델(`domain/instruments.py`, 기존 `Market` 호환 유지), 서머타임·미국 조기 폐장·한국 공휴일/임시공휴일 수동 덮어쓰기 장 상태 엔진(`core/markets/sessions.py`), UTC 저장·KST 표시·미래 누출 없는 공통 시점 정렬(`core/markets/time_sync.py`), 액면분할/배당 보정 및 거래대금 비교(`core/markets/adjustments.py`), 전구별 규칙 프로필 및 제2본부 휴장 갭 충격 오탐 억제(`core/markets/theaters.py`, `situation_room.py`), 공통 수집 계약(`core/markets/feed_contract.py`, `adapters/sources.py`), 집무실 전구·장 상태 배지.
- Phase 13 완료 내용: FOMC·CPI·고용·네 마녀의 날 48시간 이벤트 대기 및 시나리오 확률 폭 확대(`core/markets/events.py`), 크로스마켓 교차검증 ⑬ 동조 붕괴·⑪ 금리/달러 역풍·김치 프리미엄·VIP 3대 안건(`core/research/cross_market.py`), 제2본부 주식 갭 상승/하락·메우기 및 동시간대 거래량 비교(`situation_room.py`), 미국 지수·ETF(Stooq/Yahoo)·거시(FRED/ECOS)·Upbit 수집 어댑터와 전구별 독립 폴백(`adapters/us_macro_sources.py`, `situation_vm.py`), 집무실 전구 상황판·이벤트 띠·VIP 안건 3건 UI(`ExecutiveBriefPage.tsx`).
- Phase 14 완료 내용: `core/research/inspectorate.py`의 예측 무결성 해시·24봉 만기 후 Brier 채점·월간 감찰/본부 성적표/가중치 조정 건의, 감찰관실 SQLite 예측·채점·VIP 결재 Append-Only 원장 및 UPDATE/DELETE 차단 트리거, 재시작 후 만기 자동 채점, 제6본부 동일 패턴 20건 미만 표본 부족 경고, `/inspectorate` 화면과 `/api/situation/inspectorate/*` 경로 구현 및 전용 테스트(`tests/test_phase14_inspectorate.py`)·화면 단위 테스트 검증 완료.
- 다음 계획: Phase 14~16 통합 상황실 확장 로드맵은 `docs/ROADMAP_V2.md`. 실주문 연결은 범위 밖으로 영구 제외.
- 핵심 결정: `core/`는 UI/웹/DB/네트워크를 import하지 않으며, 백악관 6대 참모 부서 교차검증·레드팀 반대 심문·VIP 3줄 브리핑을 `core/research/situation_room.py`에서 순수 도메인 로직으로 산출. 외부 AI 게이트웨이(`BAZE_API_KEY`/`BAZE_API_BASE`) 미설정 또는 장애 시에도 내장 규칙 기반 해독·시나리오 폴백으로 중단 없이 동작. 프론트엔드 빌드 산출물은 커밋하지 않고 CI에서 생성.
