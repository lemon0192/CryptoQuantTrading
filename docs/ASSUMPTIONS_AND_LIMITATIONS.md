# 가정 및 한계 (Assumptions and Limitations)

> [!CAUTION]
> **실거래 및 투자 자문 금지 고지**
> CryptoQuantTrading v1.0.0은 **연구·시뮬레이션 전용(`live_trading_enabled: false`, `simulation_only: true`)** 시스템입니다. 실계좌 주문 전송 기능, 실거래 API 키 관리, 브로커 연동 코드는 존재하지 않습니다. 백테스트 및 모의투자 결과는 과거 데이터와 모델 가정 위에서 계산된 근사치이며 미래 수익을 보장하지 않고, 어떠한 형태의 투자 자문이나 매매 권유도 구성하지 않습니다.

---

## 1. 가상 체결(Paper/Simulated Execution) vs 실거래(Real-World Live Execution) 비교

시뮬레이션 엔진(`VirtualExecutionSession`)과 모의투자 실행 환경은 재현성과 결정론적 검증을 위해 실제 거래소 환경의 복잡성을 의도적으로 단순화합니다. 연구 결과를 해석할 때 반드시 아래 차이를 고려해야 합니다.

| 구분 | CryptoQuantTrading 시뮬레이션 / 모의투자 | 실제 거래소 실거래 (Real-World Live Execution) |
|---|---|---|
| **체결 가격 및 타이밍** | 바(Bar) 종가 시점 시그널 생성 → **다음 바(`T+1`) 시가(Open)** 기준 결정론적 체결 (`Observation` 인과 재생) | 네트워크 왕복 지연(RTT), 매칭 엔진 큐 대기, 주문 접수~체결 사이 틱 변동 발생 |
| **호가창(Orderbook) 및 유동성** | OHLCV 바 단위 집계 + 고정 bps 기반 수수료·슬리피지 모델 및 최소 주문 금액/부분체결·거절 규칙 시뮬레이션 | L2/L3 호가 깊이(Depth), 지정가 대기열 우선순위(Queue Priority), 대량 주문 시 시장 충격(Market Impact), 호가 급변 시 부분 체결/미체결 |
| **포지션 및 자본 구조** | 현물 **Long / Flat** (무레버리지·비마진) 기준 평가 | 선물/마진 거래의 펀딩비(Funding Rate), 증거금 유지율, 강제 청산(Liquidation), ADL, 차입 이자 발생 |
| **거래소 장애 및 정책 변경** | `STRICT_OBSERVED` 데이터 계약 및 장애 시 안전 폴백(`WAIT` 전환)을 테스트 환경에서 검증 | API Rate Limit 초과, WebSocket 단절, 거래소 점검, 입출금/거래 정지, 수수료 등급 변경 등 예측 불가능한 운영 장애 |
| **주문 실행 보장** | SQLite WAL 멱등성/크래시 복구 하에서 내부 상태 일관성 보장 | 거래소 미확인 체결(Timeout 후 실제 체결 발생), 중복 방지 키 만료, 잔고 잠금 불일치 가능 |

---

## 2. 데이터 계약 및 결측(Gap) 처리 한계

1. **바 단위(OHLCV) 해상도 한계**
   - 캔들 내 고가·저가 도달 순서(Intra-bar path)가 보존되지 않으므로, 동일 바 내부에서의 초단타 체결 순서나 스톱로스/테이크프로핏 동시 도달 경로는 정확히 재현할 수 없습니다.
2. **`STRICT_OBSERVED` vs `THEORETICAL_RECONSTRUCTION`**
   - 실제 관측되지 않고 보간/재구성된 데이터는 `STRICT_OBSERVED` 검증에서 구별·차단됩니다. 데이터 갭이나 결측 구간에서는 임의 보간 대신 전략 평가 및 모의투자 진입을 보류(`WAIT`)하거나 실패로 처리하도록 설계되었습니다.
3. **표본 규모 및 생존 편향(Survivorship Bias)**
   - 사용자가 직접 수집·스냅샷화한 심볼과 기간에만 결과가 의존하므로, 상장 폐지 심볼 누락이나 특정 강세장/약세장 편중을 별도로 통제해야 합니다.

---

## 3. AI 리서치 · 블라인드 리플레이 · 모델 드리프트 한계

1. **`HISTORICAL_REPLAY` 사전학습 지식 누수(Prior-Knowledge Leakage) 위험**
   - 과거 시점 데이터를 AI에게 제시하는 `HISTORICAL_REPLAY` 모드에서는 블라인드 타임스탬프 잠금을 적용하더라도 대규모 언어 모델(LLM)의 사전학습(Pretraining) 기억 속에 과거 거시 사건·시장 결과가 이미 포함되어 있을 위험을 완전히 배제할 수 없습니다.
   - 따라서 본 시스템은 리포트(`build_unified_evaluation_report`)에서 `ai_historical_replay`와 실제 미래 데이터를 실시간 관찰하는 `ai_forward_live_paper`를 엄격히 분리하며, `Buy & Hold`, 단순 규칙 기반(`rule_baseline`), AI 비활성 대조군(`ai_disabled_control`) 및 거래 비용·AI API 비용 차감 후 순성과를 함께 비교합니다.
2. **근거 원장 및 인용 검증의 범위**
   - `verify_forecast_citations` 및 `EvidenceLedger`는 근거 ID 누락, 존재하지 않는 ID 인용, 미확인 루머(`UNCONFIRMED_RUMOR`) 승격, 미래 시점 근거 인용, 프롬프트 인젝션 및 스키마 우회를 차단(`run_ai_safety_audit_suite` 6개 벡터 검증)합니다. 그러나 제공된 외부 원문/뉴스 피드 자체의 사실 오류까지 독립적으로 검증하지는 못합니다.
3. **외부 장애 및 모델 드리프트 시 `WAIT` 전환**
   - 외부 API 타임아웃, 스키마 검증 실패, 또는 `ModelDriftMonitor`가 드리프트 임계치 초과를 감지하면 `apply_drift_guard`가 신호를 차단하고 안전한 `WAIT` 상태로 전환합니다. 이는 손실 방어에는 유리하나, 시장 급변 구간에서 기회비용(미진입)이 증가할 수 있습니다.
4. **평가 불가 지표의 `N/A` 보고 원칙**
   - 샘플 수 부족, 0으로 나누기, 비용/데이터 미확정 등 통계적 신뢰성을 담보할 수 없는 지표는 `MetricValue.na(...)`로 처리하여 임의 추정치나 과장된 수치를 보고하지 않고 사유를 함께 표시합니다.

---

## 4. 성능 · 확장성 및 운영상 가정

1. **로컬 단일 노드 아키텍처 가정**
   - 저장소는 로컬 SQLite(WAL)와 Parquet 스냅샷(`snapshots/**/*.parquet`) 및 DuckDB 질의를 기반으로 동작합니다. 초고빈도 틱(Tick/L3) 처리나 다중 노드 분산 저지연 체결 엔진을 목표로 하지 않습니다.
2. **차트 뷰포트 다운샘플링**
   - `35,040`바(15분봉 약 1년치) 규모의 대용량 백테스트에서도 UI 프리즈 없이 반응성을 유지하기 위해 차트 렌더러(`ChartFrame`)는 기본적으로 최대 `480`개 캔들 및 에쿼티 포인트로 다운샘플링하여 표시합니다. 세부 바 단위 수치는 Parquet 스냅샷 질의(`cqt query-snapshot`) 또는 JSON 리포트를 통해 확인해야 합니다.
3. **오프라인 번들 이식성**
   - `export_offline_bundle` / `import_offline_bundle`은 SHA-256 검증, 경로 탈출/심볼릭 링크 차단, WAL 사이드카 정리를 수행하지만, 서로 다른 운영체제/파일시스템 간 대용량 아카이브 전송 시 디스크 여유 공간 및 쓰기 권한이 필요합니다.

---

## 5. 금지된 사용 및 범위 밖 기능

- 실계좌 자동매매 브릿지 연결, API Secret 저장, 실주문 라우팅 (아키텍처상 `core/` AST 정적 검사 및 감사 스위트로 금지)
- HFT/초단타 L2 오더북 마켓메이킹 백테스트
- 레버리지 선물/옵션 청산 엔진 시뮬레이션
- 수익률 보증, 투자 자문, 재무 설계 대행
