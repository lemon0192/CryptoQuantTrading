# Phase 6 검수 기록 (v0.6.0 — 연구 실험실·맥락 추론 AI)

> **기준 날짜:** 2026-11-13  
> **대상 버전:** `0.6.0` (자율성 Level 1)  
> **관련 ADR:** [ADR-0007](./decisions/0007-phase6-research-lab-and-ai-context.md)

## 1. 구현 범위 (`P6-A` ~ `P6-H`)

- **P6-A (결정론적 실험 계보 & Append-Only 원장):**
  - `ExperimentSpec`, `ExperimentRecord`, `InMemoryExperimentLedger`, `canonical_sha256`, `compute_candles_digest`, `compute_result_digest`, `run_reproducible_experiment`([experiments.py](../src/cryptoquanttrading/core/research/experiments.py)) 및 SQLite Append-Only `ResearchStore`([research_store.py](../src/cryptoquanttrading/storage/research_store.py)) 구현.
  - 동일 입력/시드/버전 재실행 시 동일 `experiment_id` 및 `result_digest` 보장, 위조·불일치 `StorageError` 차단 검증([test_research_experiments.py](../tests/test_research_experiments.py)).
- **P6-B (공정 전략 비교):**
  - `ComparisonMismatchWarning`, `StrategyComparisonRow`, `StrategyComparisonReport`, `compare_experiment_records`, `run_fair_strategy_comparison`([comparison.py](../src/cryptoquanttrading/core/research/comparison.py)) 구현.
  - 동일 기간·시장·초기자본·수수료/슬리피지·스냅샷·가용성 모드 비교 및 조건 불일치 시 명시적 경고 발생 검증([test_research_comparison.py](../tests/test_research_comparison.py)).
- **P6-C (제한된 Grid Search & 탐색 이력 보존):**
  - `CandidateStatus`, `GridSearchBudget`, `GridCandidateRecord`, `GridSearchReport`, `run_bounded_grid_search`([grid_search.py](../src/cryptoquanttrading/core/research/grid_search.py)) 구현.
  - 탐색 예산(`max_evaluations`) 초과 차단, `SELECTED`/`REJECTED`/`FAILED` 전 후보 보존, 다중검정 과적합 경고 검증([test_research_grid_search.py](../tests/test_research_grid_search.py)).
- **P6-D (Walk-Forward · 홀드아웃 · 민감도 분석):**
  - `WalkForwardFoldResult`, `WalkForwardReport`, `SensitivityCell`, `SensitivityReport`, `run_walk_forward_validation`, `run_sensitivity_analysis`([validation.py](../src/cryptoquanttrading/core/research/validation.py)) 구현.
  - 시간순 학습/OOS 폴드 평가, 최종 홀드아웃 구간의 탐색 미사용 격리·보존, 파라미터/비용 민감도 분석 검증([test_research_validation.py](../tests/test_research_validation.py)).
- **P6-E (`EvidenceLedger` — 사실·소문·해석·반증 분리):**
  - `LedgerClaimCategory`, `EvidenceRecord`, `ExcludedEvidenceRecord`, `EvidenceLedger`([evidence.py](../src/cryptoquanttrading/core/research/evidence.py)) 구현.
  - 미확인 공개 소문, URL/스냅샷 출처 누락, 공개·관측 시각 미확인 또는 미래 항목의 strict replay 입력 차단 검증([test_research_evidence.py](../tests/test_research_evidence.py)).
- **P6-F (`ScenarioPlanner` & 불변 `ForecastRevisionLog`):**
  - `ScenarioTriad`, `RevisionEntry`, `ForecastRevisionLog`, `ScenarioPlanner`([scenarios.py](../src/cryptoquanttrading/core/research/scenarios.py)) 구현.
  - 상승·하락·횡보 조건부 경로(트리거/무효화) 구성, 판정 전 해시 잠금, 사후 수정 시 기존 기록 변경 없이 신규 `revision` 추가 검증([test_research_scenarios.py](../tests/test_research_scenarios.py)).
- **P6-G (`AIContextAnalyst` 포트 · 규칙형/Mock · 선택형 로컬 LLM 어댑터):**
  - `AIContextAnalyst`, `AnalysisRequest`, `FilteredAnalysisContext`, `ContextualThesisResponse`, `AnalystOutcomeStatus`, `AnalystOutcome`, `RuleBasedContextAnalyst`, `MockContextAnalyst`, `evaluate_context_safely`([analyst.py](../src/cryptoquanttrading/core/research/analyst.py)) 및 `OptionalLocalLLMContextAnalyst`([local_llm.py](../src/cryptoquanttrading/adapters/ai/local_llm.py)) 구현.
  - 타임아웃·JSON 스키마 오류·소문/미존재 근거 인용·허용 외 전략·정량 지표 충돌 시 즉시 `WAIT`(`target_weight=0`) 안전 기권 폴백, LLM 미설치 환경에서 규칙형 오프라인 실행, 로컬 HTTP 어댑터 및 원격 호스트 기본 차단 검증([test_research_analyst.py](../tests/test_research_analyst.py)).
- **P6-H (격리된 AI 가설·전략 후보 인터페이스):**
  - `HypothesisStatus`, `StrategyCandidateProposal`, `CandidateLifecycleEntry`, `HypothesisRegistry`([candidates.py](../src/cryptoquanttrading/core/research/candidates.py)) 구현.
  - 임의 코드 문자열/`auto_live_execution_allowed`/`auto_code_mutation_allowed` 차단, `CANDIDATE` → `SANDBOX_EVALUATED` → 사람 수동 승인(`MANUALLY_APPROVED_FOR_RESEARCH`) 전이 강제, AI 자기승인 및 실거래 실행 경로 영구 차단 검증([test_research_candidates.py](../tests/test_research_candidates.py)).

## 2. 검증 결과 (`v0.6.0`)

| 항목 | 실행 명령 | 결과 | 비고 |
|---|---|---|---|
| editable 설치 & 정합성 | `.\.venv\Scripts\python.exe -m pip install -e ".[dev]"` / `pip check` | 통과 | `cryptoquanttrading==0.6.0`, `No broken requirements found.` |
| 바이트코드 컴파일 | `.\.venv\Scripts\python.exe -m compileall -q src` | 통과 | 오류 없음 |
| 전체 자동 테스트 | `$env:CQT_REQUIRE_STORAGE_DEPS="1"; .\.venv\Scripts\python.exe -m pytest -q` | **177 passed, 0 failed, 0 skipped** | Phase 0–5 전체 + Phase 6 신규 테스트(`P6-A` ~ `P6-H`) 및 `core/` AST 순수성 검사 포함 |
| 정적 분석 | `.\.venv\Scripts\python.exe -m ruff check .` | 통과 | `All checks passed!` |
| CLI / 버전 / 상태 | `cqt version`, `cqt doctor --json` | 통과 | `version: "0.6.0"`, `phase: 6`, `live_trading_enabled: false` |
| 원격 GitHub Actions CI | PR #6 (Ubuntu/Windows × Python 3.12/3.13) | PR 푸시 후 확인 | 커밋 및 푸시 후 CI 4/4 통과 확인 예정 |

## 3. 제한사항 및 Phase 7 전제 조건

- **자율성 Level 1 범위:** AI는 맥락 종합·시나리오 구성·파라미터 가설 제안만 수행하며, 과거 블라인드 리플레이 루프(`ReplayClock`), 자율 가상매매 코디네이터(`AIStrategyCoordinator`), 일관된 리스크 게이트(`RiskGate`) 통합은 Phase 7(`P7-A` ~ `P7-E`) 범위입니다.
- **비실거래 및 로컬 우선:** `live_trading_enabled: false`, `simulation_only: True` 계약이 유지되며, 선택형 로컬 LLM 어댑터 역시 명시적 `allow_remote=True` 없이는 로컬호스트만 허용하고 연결 불가 시 안전하게 `WAIT` 기권 처리합니다.
