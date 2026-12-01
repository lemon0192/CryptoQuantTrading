# ROADMAP — 구현 상태 (Phase 0–9 완료 · v1.0.0)

| Phase | 범위 | Exit Gate |
|---|---|---|
| **0 (done)** | 패키지, 설정, 로그, 오류, 도메인 계약, 테스트, CI, 설계 문서 | 새 환경 설치, CLI, 자동 테스트 통과 |
| **1 (done)** | Bybit 현물 OHLCV, 기간 분할 수집, 이어받기, API 제한 대응 | 같은 요청 반복 시 중복 없이 복구 (실거래소 스모크·단위·통합 검증 완료) |
| **2 (done; v0.2.1)** | Raw/Normalized/Snapshot, Parquet/DuckDB/SQLite, 품질·가용성 모드 검증 | 동일 스냅샷 재조회·SHA256 해시·오프라인 조회·CI 4개 매트릭스 검증 |
| **3 (done; v0.3.0)** | `Observation`/`Signal`/`StrategyConfig`/`Forecast` 계약, SMA/RSI/Donchian 지표, 내장 전략 4종, Snapshot→Signal CLI | 미래 봉 변경 시 과거 신호 불변 · 수작업 검산 · DB/HTTP/GUI/주문 격리 |
| **4 (done; v0.4.0)** | T+1 시가 체결, 현물 Long/Flat 원장, 수수료/슬리피지/로트, `cqt backtest` CLI, 주입형 `MarketClock` & `advance_one_bar` | 수작업 Golden 검산 · 장부 대사 불일치 0 · 증분/배치 동등성 |
| **5 (done; v0.5.0)** | 누적/연환산 수익률, MDD·회복기간, Sharpe/Sortino/Calmar, 거래통계·비용 전/후 성과, JSON/CSV 스트레스 보고서(`cqt report`), 예측 Brier/보정/기권율·기준선 평가 | 수작업 검산 일치 · N/A+사유 표기 · 원장 대사 일치 · 미래 평가 레이블 차단 |
| **6 (done; v0.6.0)** | 연구 실험실·맥락 추론 AI (`ExperimentSpec`/Append-Only 원장, 공정 비교, Grid Search, Walk-Forward/홀드아웃, `EvidenceLedger`, `ScenarioPlanner`/Revision, `AIContextAnalyst`/선택형 로컬 LLM, 격리된 `HypothesisRegistry`) | 동일 입력 재현 · OOS/홀드아웃 보존 · 엄격 리플레이 출처 검증 · 오류/충돌 시 `WAIT` 기권 · 수동 승인 전 후보 격리 |
| **7 (done; v0.7.0)** | 과거 리플레이·AI 자율 가상매매 (`ReplayClock`/`ObservationGate`, 블라인드 리플레이, `PaperExecutionSession`, `ForwardPaperEngine`/`PaperStore`, `AIStrategyCoordinator`, `RiskGate`, 3-Arm 비교 벤치마크, 타임아웃/JSON/프롬프트 인젝션 `WAIT` 방어) | 미래 정보 누출 0 · 실주문 경로 0 · AI 장애/오염 시 안전 `WAIT` |
| **8 (done; v0.8.0)** | PySide6/QML Windows 연구 워크스테이션 (`P8-A` ~ `P8-G`: 워커 격리/취소, 데이터 카탈로그, 백테스트 패리티, GPU SceneGraph 차트/LTTB, 실험·근거·리비전·내보내기, 블라인드 리플레이 축 격리, 모의투자·`RiskGate` 모니터, `cqt ui --smoke`) | 워커 취소 무결성 · 원장/차트/백테스트 패리티 · 미래 축 누출 0 · 실주문 컨트롤 0 |
| **9 (done; v1.0.0)** | `P9-A`~`P9-G`: E2E 통합·AST/실거래 차단 감사, 장애·WAL 크래시 복구, O(N) 리플레이 최적화 & 35,040바 15m 벤치마크, 마이그레이션·오프라인 번들·QML 패키징 검증, AI 안전 6벡터·모델 드리프트·인용 검증, Walk-Forward OOS/Holdout/4대 비교군 통합 평가, SHA-256 릴리즈 매니페스트 & v1.0.0 공식 문서 | 전 매트릭스 CI 통과(skip 0, fail 0) · 우회/실주문 0 · 35,040바 무프리즈 · v1.0.0 릴리즈 게이트 통과 |

**MVP 및 v1.0.0에서는 실주문을 제출하지 않는다 (`live_trading_enabled: false`, `simulation_only: true`).**

이후 단계(Phase 10 상황실 ~ Phase 16 코인·주식·거시 통합 상황실)는 [ROADMAP_V2.md](./ROADMAP_V2.md)를 참고하십시오.

Phase 0~9(`v1.0.0`) 전 과정을 완료했습니다. 상세 검수 내역은 [PHASE9_ACCEPTANCE.md](./PHASE9_ACCEPTANCE.md), [RELEASE_NOTES_v1.0.0.md](./RELEASE_NOTES_v1.0.0.md), [ADR-0010](./decisions/0010-phase9-v1-release-readiness.md)을 참고하십시오.
