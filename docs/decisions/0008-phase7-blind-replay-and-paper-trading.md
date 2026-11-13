# ADR-0008: Phase 7 블라인드 과거 리플레이·실시간 가상매매·AI 전략 선택 및 독립 리스크 게이트 (자율성 Level 2)

- 상태: 승인됨 (Phase 7 `v0.7.0`)
- 날짜: 2026-11-13
- 관련 문서: [ARCHITECTURE.md](../ARCHITECTURE.md), [BACKTEST_SPEC.md](../BACKTEST_SPEC.md), [0007-phase6-research-lab-and-ai-context.md](./0007-phase6-research-lab-and-ai-context.md)

## 배경

Phase 6(자율성 Level 1)의 맥락 분석 및 격리 가설 위에서 자율성 Level 2(과거 블라인드 리플레이 및 실시간 데이터 기반 AI 가상매매)로 이행할 때 다음 다섯 가지 위험을 구조적으로 차단해야 한다.

1. **과거 리플레이 중 미래 봉·미래 증거·지표 캐시 오염:** 리플레이 루프, UI, AI 컨텍스트, 지표 캐시가 `as_of` 이후의 가격·종가·뉴스를 미리 참조할 위험.
2. **예측 사후 변경:** 결과를 확인한 뒤 이전 시점의 예측 확률·시나리오·무효화 조건을 고쳐 쓰는 사후 편향(Hindsight Bias).
3. **모의계좌·백테스트 체결 불일치 및 실거래 오발송:** 백테스트와 가상매매가 서로 다른 체결/수수료 규칙을 쓰거나, 모의 실행 계정에 API 키·실주문 엔드포인트가 유입될 위험.
4. **AI의 직접 주문·리스크 정책 우회:** LLM/프롬프트가 승인되지 않은 전략을 실행하거나 `RiskGate` 한도(최대 비중, 일손실, MDD, 데이터 지연, 비상정지)를 해제·우회할 위험.
5. **AI 장애 및 프롬프트 인젝션:** 타임아웃, 깨진 JSON, 어댑터 오류, 외부 텍스트 내 프롬프트 인젝션 시 무분별한 포지션 진입 위험.

## 결정

1. **인과적 게이트 & 블라인드 리플레이 (`core.paper.gate`, `core.paper.blind_replay`)**
   - `ReplayClock`은 단조 증가만 허용하며 `ObservationGate`는 `as_of` 이후 봉·근거를 차단하고 `(as_of, availability_mode)` 키로 격리된 지표/관측 캐시와 `assert_no_future_leak` 검증을 제공한다.
   - `BlindReplaySession`은 `BlindTargetMask`로 미래 구간을 마스킹한 뒤 `predict_and_lock`으로 `forecast_id`와 예측·시나리오를 잠그고, 다음 봉 공개(`reveal_and_advance`) 이후 해당 시점 예측의 수정을 영구 봉인한다.
2. **가상지갑 패리티 & 포워드 페이퍼 영속화 (`core.paper.wallet_runner`, `forward`, `storage.paper_store`, `data.paper`)**
   - `PaperAccountConfig`는 실거래 플래그·API 키·주문 URL을 차단(`simulation_only=True`)하며, `PaperExecutionSession`은 Phase 4 `VirtualExecutionSession`과 `SpotWalletLedger`를 그대로 재사용해 배치 백테스트와 bit-for-bit 동일한 체결·잔고 패리티를 보장한다.
   - `ForwardPaperEngine`과 `ForwardPaperService`(읽기 전용 `BybitKlineSource`)는 중단·중복·지연 데이터를 검출해 결정론적으로 처리하고, `PaperStore`(`paper_trading.sqlite3`)가 체크포인트 SHA256 다이제스트 검증과 `paper_step_audits` 중복 방지 원장을 유지한다.
3. **AI 전략 선택자 & 독립 결정론적 `RiskGate` (`core.paper.coordinator`, `core.paper.risk_gate`)**
   - `AIStrategyCoordinator`는 `RULE_ONLY`, `HYBRID`, `AI_ADVISORY` 모드를 지원하며 `ApprovedStrategyCatalog`(감사·승인된 전략 화이트리스트) 또는 `WAIT`만 제안할 수 있고 직접 주문 API를 갖지 않는다.
   - `RiskGate`는 AI 및 프롬프트와 격리된 `RiskPolicyConfig`(`configured_by` 비AI 검증, `ai_override_allowed=False`)를 기준으로 최대 비중·일손실·최대낙폭·데이터 신선도·미확인 소문 비중·비상정지를 강제하며 정책 우회 시도를 `REJECTED_POLICY_BYPASS`로 차단한다.
4. **3-Arm 대조 벤치마크 & 장애/인젝션 `WAIT` 방어 (`core.paper.benchmark`, `core.paper.hardening`)**
   - `run_controlled_replay_comparison`은 동일 조건에서 `Rule Baseline`, `AI-Disabled Replay`, `AI-Enabled Hybrid` 3개 군과 `DataOriginTrustTier`를 대조 보고서(`ControlledReplayBenchmarkReport`)로 산출한다.
   - `evaluate_resilient_paper_cycle`은 `sanitize_evidence_view`/`detect_prompt_injection`으로 프롬프트 인젝션을 격리 차단하고, AI 타임아웃·깨진 JSON·어댑터 오류·리스크 거절 시 무조건 안전한 `WAIT`(`approved_weight=0`)와 SHA256 `FailureAuditRecord`를 남긴다.

## 결과

- `core/` AST 순수성 경계(`sqlite3`/HTTP/소켓/GUI/`adapters`/`storage` import 금지), `live_trading_enabled: false`, `simulation_only=True` 계약이 전 모듈에서 유지된다.
- Phase 8(데이터 카탈로그 UI & 차트) 및 Phase 9(모의투자·리서치·AI 어시스턴트 UI)가 `core.paper`, `PaperStore`, `ForwardPaperService`, `ControlledReplayBenchmarkReport`를 그대로 UI에 바인딩할 수 있다.
