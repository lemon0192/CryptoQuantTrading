# ROADMAP — 구현 상태 (Phase 0–4 완료 · v0.4.0)

| Phase | 범위 | Exit Gate |
|---|---|---|
| **0 (done)** | 패키지, 설정, 로그, 오류, 도메인 계약, 테스트, CI, 설계 문서 | 새 환경 설치, CLI, 자동 테스트 통과 |
| **1 (done)** | Bybit 현물 OHLCV, 기간 분할 수집, 이어받기, API 제한 대응 | 같은 요청 반복 시 중복 없이 복구 (실거래소 스모크·단위·통합 검증 완료) |
| **2 (done; v0.2.1)** | Raw/Normalized/Snapshot, Parquet/DuckDB/SQLite, 품질·가용성 모드 검증 | 동일 스냅샷 재조회·SHA256 해시·오프라인 조회·CI 4개 매트릭스 검증 |
| **3 (done; v0.3.0)** | `Observation`/`Signal`/`StrategyConfig`/`Forecast` 계약, SMA/RSI/Donchian 지표, 내장 전략 4종, Snapshot→Signal CLI | 미래 봉 변경 시 과거 신호 불변 · 수작업 검산 · DB/HTTP/GUI/주문 격리 |
| **4 (done; v0.4.0)** | T+1 시가 체결, 현물 Long/Flat 원장, 수수료/슬리피지/로트, `cqt backtest` CLI, 주입형 `MarketClock` & `advance_one_bar` | 수작업 Golden 검산 · 장부 대사 불일치 0 · 증분/배치 동등성 |
| 5 | 수익률, MDD, Sharpe, 거래 통계 및 비용 분석 | 독립 검산값과 일치 |
| 6 | 실험 기록, 비교, Grid Search, Walk-Forward | 동일 입력 결과 재현 |
| 7 | PySide6/QML UI, 워커/취소/에러 상태 | UI 종료·취소 중 데이터 손상 없음 |
| 8 | 회귀/부하/배포 검수, Windows 패키지 | 깨끗한 환경에서 설치·재현 |

**MVP에서는 실주문을 제출하지 않는다.**

후속 버전: v0.2 파생/선물 연구 → v0.3 거시경제/통화량 → v0.4 뉴스 이벤트 연구 → v0.5 온체인/ML 연구 → v0.6 모의매매 → v1.0 통제된 실거래.

Phase 4(`P4-A` ~ `P4-E`, `v0.4.0`)까지 완료했습니다. 상세 검수 내역은 [PHASE4_ACCEPTANCE.md](./PHASE4_ACCEPTANCE.md) 및 [ADR-0005](./decisions/0005-phase4-shared-virtual-execution-core.md)를 참고하십시오. 다음 단계는 Phase 5(`P5-A` ~ `P5-E` — 리스크·성과·예측 검증)입니다.
