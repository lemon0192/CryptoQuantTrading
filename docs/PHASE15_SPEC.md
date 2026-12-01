# Phase 15 구현 명세 — 공시 · 한국 전구 개통 (`v1.6.0`)

> 기준 로드맵: [ROADMAP_V2.md](./ROADMAP_V2.md) §Phase 15  
> 선행 완료: Phase 11(수집 안정화) · Phase 12(다중 자산·장 상태 엔진) · Phase 13(미국/거시 전구) · Phase 14(감찰관실)  
> 불변 원칙: 실주문 경로 0(`live_trading_enabled: false`), `core/` 순수성(UI/웹/DB/네트워크 비의존), 모든 시각 UTC 저장 + `available_at` 기록, 외부 장애 시 규칙 기반 폴백.

---

## 1. 목표 및 범위

미국 공시(SEC EDGAR)와 한국 공시(DART)·한국 시세/수급(조회 전용)을 상황실에 연결하고, 제2본부 수급 감시·제5본부 교차검증 ⑦~⑫·제6본부 레드팀 5대 규칙·**미국 밤장 → 한국 아침장 개장 전 브리핑**을 완성합니다.

## 2. 모듈별 구현 계획

| 영역 | 대상 파일 (예정) | 핵심 구현 내용 |
|---|---|---|
| **공시 어댑터** | `adapters/disclosures/sec_edgar.py`, `dart_openapi.py` | SEC EDGAR 8-K·10-Q·Form 4(연락처 User-Agent + 초당 요청 제한 준수), DART 오픈API(유상증자·전환사채·자사주·주요사항보고). 키 미설정·장애 시 안전 폴백. |
| **한국 시세·수급** | `adapters/kr_market_sources.py` | KRX 정보데이터시스템 / 공공데이터포털 / 공개 시세 조회 전용 어댑터. 주문 API·계좌 연결 경로 일절 없음. |
| **도메인·규칙** | `core/research/disclosures.py` | 희석 공시(유상증자·CB/BW) 기본 악재 규칙, 내부자 매도/매수 분류, 한국 수급(외국인·기관·개인 순매수, 공매도/신용, 환율 급등+외국인 순매도) 판정. |
| **교차검증·레드팀** | `core/research/cross_market.py`, `situation_room.py` | 교차검증 ⑦ 실적 괴리, ⑧ 갭 방어 실패, ⑨ 내부자 매도+호재, ⑩ 지수만 강한 장, ⑪ 금리 역풍 랠리, ⑫ 희석 공시 충격. 레드팀 5대 규칙(이벤트 전 확률 상한, 선반영 질문, 반대 방향 자산 공개, 단일 근거 경고, 저유동성 할인). |
| **장전 브리핑·UI** | `ui/situation_vm.py`, `web/routers/situation.py`, `ExecutiveBriefPage.tsx` | 미국 밤장 마감 → 한국 아침장 개장 전 브리핑 배너/카드, 한국 전구 장 상태·수급 패널, 공시 1급 분류 카드. |

## 3. Exit Gate (완료 기준)

1. 공시 원문 → 제5본부 `1급 공식 확인` 분류 정확도 검증
2. 유상증자·전환사채 등 희석 공시 자동 악재 판정 테스트 통과
3. 한국 공휴일·임시공휴일 장 상태 엔진 정상 처리 (`core/markets/sessions.py` 연계)
4. 주문 엔드포인트 호출 경로 0 (`audit_codebase_invariants` 통과)
5. `pytest -q`, `ruff check src tests`, `npm run build`, `vitest run` 전체 통과
