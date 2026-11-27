# CryptoQuantTrading v0.7.0 — Phase 7 과거 리플레이·AI 자율 가상매매 (자율성 Level 2)

## 주요 구현 내역

- **P7-A 시점 `ReplayClock` & 미래 누출 차단 `ObservationGate` (`core.paper.gate`):**
  - 단조 `ReplayClock`, `ObservationGate`, `GateStepView`, `(as_of, mode)` 키 격리 지표/관측 캐시, `assert_no_future_leak` 재귀 검증으로 리플레이·UI·AI 컨텍스트의 미래 봉/근거 참조를 원천 차단합니다.
- **P7-B 블라인드 리플레이 & 예측/시나리오 사전 잠금 (`core.paper.blind_replay`):**
  - `BlindTargetMask`, `BlindReplayPhase`, `LockedStepPrediction`, `RevealStepResult`, `BlindReplaySession`을 통해 결과 공개 전 `forecast_id`·예측·시나리오를 잠그고 사후 변경을 봉인합니다.
- **P7-C 가상 계좌(Paper Trading) 실행기 (`core.paper.wallet_runner`):**
  - `PaperAccountConfig`(실거래 키/플래그/주문 엔드포인트 차단), `PaperExecutionSession`, `PaperStepAudit`로 Phase 4 `VirtualExecutionSession`/`SpotWalletLedger`를 재사용해 백테스트와 동일한 체결·잔고 패리티를 유지합니다.
- **P7-D 포워드 페이퍼 트레이딩 엔진 & 영속 저장 (`core.paper.forward`, `storage.paper_store`, `data.paper`):**
  - `ForwardPaperEngine`과 읽기 전용 `BybitKlineSource` 기반 `ForwardPaperService`, SQLite `PaperStore`(`paper_trading.sqlite3`)를 구현해 지연·중단·중복 봉 복구 및 SHA256 체크포인트 재시작 정합성을 검증합니다.
- **P7-E AI 전략 선택 코디네이터 (`core.paper.coordinator`):**
  - `CoordinatorMode`(`RULE_ONLY` / `HYBRID` / `AI_ADVISORY`), `ApprovedStrategyCatalog`, `DecisionProposal`, `AIStrategyCoordinator`로 AI가 직접 주문하지 않고 승인된 전략 또는 `WAIT`만 제안하며 입력 다이제스트·모델/프롬프트/정책 버전을 기록합니다.
- **P7-F 독립 결정론적 `RiskGate` (`core.paper.risk_gate`):**
  - `RiskPolicyConfig`, `PortfolioRiskState`, `RiskVerdictStatus`, `RiskDecision`, `RiskGate`가 AI 프롬프트와 무관하게 최대 비중·일손실·최대낙폭·데이터 신선도·소문 비중·비상정지 및 정책 우회 시도를 독립 차단합니다.
- **P7-G 3-Arm 대조 벤치마크 (`core.paper.benchmark`):**
  - `DataOriginTrustTier`, `BenchmarkArmSummary`, `ControlledReplayBenchmarkReport`, `run_controlled_replay_comparison`으로 `Rule Baseline` vs `AI Disabled` vs `AI Hybrid` 동일 조건 비교를 제공합니다.
- **P7-H 장애·오염 방어 및 안전 `WAIT` 폴백 (`core.paper.hardening`):**
  - `detect_prompt_injection`, `sanitize_evidence_view`, `FailureAuditRecord`, `ResilientCycleOutcome`, `evaluate_resilient_paper_cycle`로 프롬프트 인젝션 격리, AI 타임아웃/깨진 JSON/어댑터 오류 시 안전한 `WAIT`(`approved_weight=0`) 폴백 및 감사 다이제스트를 보장합니다.

## 안전성 및 호환성

- `core/` AST 순수성 검사(DB/HTTP/소켓/GUI/어댑터 import 금지), `live_trading_enabled: false`, `simulation_only=True` 계약을 유지합니다.
- 기존 `catalog.sqlite3`(`SCHEMA_VERSION = 1`), `research_ledger.sqlite3` 및 Phase 0–6 CLI/데이터/백테스트/분석/연구 API 호환성을 그대로 유지합니다.
