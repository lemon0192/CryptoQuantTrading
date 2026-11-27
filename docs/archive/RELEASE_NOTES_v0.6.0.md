# CryptoQuantTrading v0.6.0 — Phase 6 연구 실험실·맥락 추론 AI (자율성 Level 1)

## 주요 구현 내역

- **P6-A 결정론적 실험 ID & Append-Only 원장 (`core.research.experiments`, `storage.research_store`):**
  - `ExperimentSpec`, `ExperimentRecord`, `canonical_sha256`, `compute_candles_digest`, `compute_result_digest`, `InMemoryExperimentLedger`, `run_reproducible_experiment` 및 SQLite Append-Only `ResearchStore`(`research_ledger.sqlite3`).
- **P6-B 동일 기준 전략 비교 (`core.research.comparison`):**
  - `compare_experiment_records`, `run_fair_strategy_comparison`, 기간·시장·초기자본·수수료·슬리피지·스냅샷 불일치 시 `ComparisonMismatchWarning` 자동 검출.
- **P6-C 제한된 Grid Search (`core.research.grid_search`):**
  - `GridSearchBudget`, `CandidateStatus` (`SELECTED` / `REJECTED` / `FAILED`), `run_bounded_grid_search`, 탈락·실패 후보 전수 기록 및 다중검정 경고.
- **P6-D Walk-Forward · 홀드아웃 · 민감도 (`core.research.validation`):**
  - `run_walk_forward_validation` (시간순 학습/OOS 폴드 + 탐색 미사용 홀드아웃 보존), `run_sensitivity_analysis` (파라미터/수수료/슬리피지 격자).
- **P6-E 근거 원장 (`core.research.evidence`):**
  - `EvidenceLedger`, `LedgerClaimCategory` (`VERIFIED_FACT`, `UNCONFIRMED_RUMOR`, `INTERPRETATION`, `COUNTER_EVIDENCE`), 출처 URL/스냅샷 및 공개·관측 시각 미확인·소문·미래 항목 strict replay 입력 차단.
- **P6-F 시나리오 플래너 & 예측 Revision (`core.research.scenarios`):**
  - `ScenarioTriad` (상승·하락·횡보), `ScenarioPlanner`, `ForecastRevisionLog` (판정 전 해시 잠금, 사후 수정 시 불변 새 `revision` 추가).
- **P6-G AI 맥락 분석 포트 & 선택형 로컬 LLM (`core.research.analyst`, `adapters.ai.local_llm`):**
  - `AIContextAnalyst`, `RuleBasedContextAnalyst` (LLM 미설치 오프라인 동작), `MockContextAnalyst`, `evaluate_context_safely` (타임아웃·스키마 오류·소문/환각 인용·정량 충돌 시 `WAIT` 안전 기권), `OptionalLocalLLMContextAnalyst` (Ollama/OpenAI 호환 로컬 HTTP 브리지).
- **P6-H AI 가설·전략 후보 격리 샌드박스 (`core.research.candidates`):**
  - `StrategyCandidateProposal`, `HypothesisRegistry`, `HypothesisStatus`, 임의 코드/자동 실거래/자동 코드 변경 영구 차단, 샌드박스 백테스트 및 사람 수동 승인 게이트.

## 안전성 및 호환성

- `core/` AST 순수성 검사(DB/HTTP/소켓/GUI/어댑터 import 금지), `live_trading_enabled: false`, `simulation_only=True` 계약을 유지합니다.
- 기존 `catalog.sqlite3`(`SCHEMA_VERSION = 1`) 스키마 및 Phase 0–5 CLI/데이터/백테스트/분석 API 호환성을 그대로 유지합니다.
