# ADR-0007: Phase 6 연구 실험실·근거 원장·맥락 추론 AI (자율성 Level 1)

- 상태: 승인됨 (Phase 6 `v0.6.0`)
- 날짜: 2026-11-13
- 관련 문서: [ARCHITECTURE.md](../ARCHITECTURE.md), [BACKTEST_SPEC.md](../BACKTEST_SPEC.md), [0006-phase5-analytics-risk-and-forecast-scoring.md](./0006-phase5-analytics-risk-and-forecast-scoring.md)

## 배경

전략 탐색과 AI 맥락 분석을 단일 실험 코드에 뒤섞으면 (1) 동일 입력 재현 실패, (2) 비교 조건이 다른 실험 결과의 부당한 순위 비교, (3) 탐색 중 실패·탈락 후보 은폐로 인한 다중검정 과적합, (4) 홀드아웃 오염, (5) 미확인 소문·미래 뉴스·정량 지표와 모순되는 AI 환각 서술의 유입, (6) AI 제안 전략의 무검증 자동 실행이라는 치명적 리스크가 발생한다.

## 결정

1. **결정론적 실험 계보 및 Append-Only 저장 분리 (`core.research.experiments` + `storage.research_store`)**
   - `ExperimentSpec`는 데이터 다이제스트·스냅샷 해시·전략/설정 해시·실행 규칙·가용성 모드·모델/프롬프트 버전·시드를 정규 SHA256 해시로 고정하여 동일 입력에 대해 동일 `experiment_id`/`result_digest`를 강제하고(`InMemoryExperimentLedger`), 불일치 시 `StorageError`로 즉시 차단한다.
   - `catalog.sqlite3`(`SCHEMA_VERSION = 1`)의 무결성을 훼손하지 않기 위해 Phase 6 영속 기록은 별도 Append-Only 저장소 `research_ledger.sqlite3`(`ResearchStore`)에 분리한다.
2. **공정 비교 · 제한 탐색 · 홀드아웃 보존 (`comparison`, `grid_search`, `validation`)**
   - `compare_experiment_records`/`run_fair_strategy_comparison`은 기간·시장·초기자본·수수료/슬리피지·스냅샷·가용성 모드 불일치 시 `ComparisonMismatchWarning`을 명시적으로 발행한다.
   - `run_bounded_grid_search`는 `GridSearchBudget` 상한을 강제하고 `SELECTED`/`REJECTED`/`FAILED` 모든 후보와 다중검정 과적합 경고를 함께 보존한다.
   - `run_walk_forward_validation`은 시간순 학습/OOS 폴드 평가 후 최종 홀드아웃 구간을 탐색에서 완전히 격리·보존한다.
3. **사실·소문·해석·반증 분리 및 시나리오 사전 고정 (`evidence`, `scenarios`)**
   - `EvidenceLedger`는 `VERIFIED_FACT`, `UNCONFIRMED_RUMOR`, `INTERPRETATION`, `COUNTER_EVIDENCE`를 구분하고 URL/스냅샷 출처·공개시각·관측시각이 없거나 미래 시점인 항목 및 소문을 strict replay 입력에서 차단한다.
   - `ScenarioPlanner`와 `ForecastRevisionLog`는 판정 전(`as_of < expires_at`) 상승·하락·횡보 3분기 시나리오(`ScenarioTriad`)와 판단을 해시로 잠그고 사후 수정은 기존 기록을 덮어쓰지 않고 새 `revision` 체인으로만 기록한다.
4. **역할 분리 기반 AI 맥락 분석 포트 및 격리된 가설 샌드박스 (`analyst`, `candidates`, `adapters.ai`)**
   - `core/research`는 HTTP/DB/GUI 의존성 없이 순수 Python + `Decimal`로 유지하며, 선택형 로컬 LLM 어댑터(`OptionalLocalLLMContextAnalyst`)는 `adapters/ai/local_llm.py`로 격리한다(기본 `localhost` 제한 및 오프라인 안전 폴백).
   - `evaluate_context_safely`는 합성 전 소문/미래 증거를 제거하고, 타임아웃·JSON 스키마 오류·인용 위반·정책 위반·정량 데이터 충돌 시 즉시 안전한 `WAIT`(`target_weight=0`) 기권 `Forecast`로 폴백한다. `RuleBasedContextAnalyst`는 LLM 없이도 완전히 동작한다.
   - `HypothesisRegistry`는 등록된 전략 템플릿과 검증된 파라미터만 허용하고(`code_payload`/`auto_live_execution_allowed`/`auto_code_mutation_allowed` 영구 차단), 샌드박스 백테스트 완료 후 사람 검토자(`reviewer_is_human=True`)의 수동 승인 없이는 연구 경로로도 승격할 수 없다.

## 결과

- `core/` AST 순수성 경계와 비실거래 원칙(`live_trading_enabled: false`, `simulation_only=True`)이 유지된다.
- Phase 7(과거 리플레이·AI 자율 가상매매, 자율성 Level 2)이 엄격 리플레이 증거 원장·시나리오·예측 Revision·가드레일을 그대로 재사용할 수 있다.
