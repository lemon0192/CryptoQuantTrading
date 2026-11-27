# Phase 7 검수 기록 (v0.7.0 — 과거 리플레이·AI 자율 가상매매)

> **기준 날짜:** 2026-11-13  
> **대상 버전:** `0.7.0` (자율성 Level 2)  
> **관련 ADR:** [ADR-0008](./decisions/0008-phase7-blind-replay-and-paper-trading.md)

## 1. 구현 범위 (`P7-A` ~ `P7-H`)

- **P7-A (`ReplayClock` & 미래 누출 차단 `ObservationGate`):**
  - `ReplayClock`, `ObservationGate`, `GateStepView`([gate.py](../src/cryptoquanttrading/core/paper/gate.py)) 구현.
  - 단조 시점 전진, `(as_of, mode)` 키로 격리된 관측/SMA 지표 캐시, `assert_no_future_leak` 재귀 검증 및 UI 요약 미래 정보 차단 검증([test_paper_gate.py](../tests/test_paper_gate.py)).
- **P7-B (블라인드 리플레이 & 예측/시나리오 사전 잠금):**
  - `BlindTargetMask`, `BlindReplayPhase`, `LockedStepPrediction`, `RevealStepResult`, `BlindReplaySession`([blind_replay.py](../src/cryptoquanttrading/core/paper/blind_replay.py)) 구현.
  - 다음 봉 공개 전 `predict_and_lock`으로 `forecast_id`·예측·시나리오 잠금 및 `reveal_and_advance` 후 사후 수정 영구 봉인 검증([test_paper_blind_replay.py](../tests/test_paper_blind_replay.py)).
- **P7-C (가상 계좌(Paper Trading) 실행기):**
  - `PaperAccountConfig`, `PaperExecutionSession`, `PaperStepAudit`([wallet_runner.py](../src/cryptoquanttrading/core/paper/wallet_runner.py)) 구현.
  - 실거래 키/플래그/주문 엔드포인트 영구 차단, Phase 4 `VirtualExecutionSession`/`SpotWalletLedger` 재사용 및 배치 백테스트와의 bit-for-bit 체결·잔고 패리티 검증([test_paper_wallet_runner.py](../tests/test_paper_wallet_runner.py)).
- **P7-D (포워드 페이퍼 트레이딩 엔진 & 영속 저장):**
  - `ForwardStalenessPolicy`, `ForwardDecisionRecord`, `ForwardPaperCheckpoint`, `ForwardPollResult`, `ForwardPaperEngine`([forward.py](../src/cryptoquanttrading/core/paper/forward.py)), SQLite `PaperStore`([paper_store.py](../src/cryptoquanttrading/storage/paper_store.py)), 읽기 전용 `BybitKlineSource` 기반 `ForwardPaperService`([paper.py](../src/cryptoquanttrading/data/paper.py)) 구현.
  - 지연·중단·중복 봉 복구, `paper_trading.sqlite3` 체크포인트 SHA256 무결성 검증 및 프로세스 재시작 동등성 검증([test_paper_forward.py](../tests/test_paper_forward.py)).
- **P7-E (AI 전략 선택 코디네이터):**
  - `CoordinatorMode`(`RULE_ONLY`/`HYBRID`/`AI_ADVISORY`), `ApprovedStrategyCatalog`, `DecisionProposal`, `AIStrategyCoordinator`([coordinator.py](../src/cryptoquanttrading/core/paper/coordinator.py)) 구현.
  - 미등록 전략 차단, 직접 주문 API 부재, 승인 전략 또는 `WAIT` 제안 및 입력 다이제스트·모델/프롬프트/정책 버전 추적 검증([test_paper_coordinator.py](../tests/test_paper_coordinator.py)).
- **P7-F (독립 결정론적 `RiskGate`):**
  - `RiskPolicyConfig`, `PortfolioRiskState`, `RiskVerdictStatus`, `RiskDecision`, `RiskGate`([risk_gate.py](../src/cryptoquanttrading/core/paper/risk_gate.py)) 구현.
  - 최대 포지션 비중 캡, 일손실/MDD/데이터 지연/미확인 소문/비상정지 차단, AI의 정책 우회·비상정지 해제 시도 영구 차단 검증([test_paper_risk_gate.py](../tests/test_paper_risk_gate.py)).
- **P7-G (3-Arm 대조 벤치마크):**
  - `DataOriginTrustTier`, `BenchmarkArmSummary`, `ControlledReplayBenchmarkReport`, `run_controlled_replay_comparison`([benchmark.py](../src/cryptoquanttrading/core/paper/benchmark.py)) 구현.
  - 동일 조건에서 `Rule Baseline` vs `AI-Disabled Replay` vs `AI Hybrid` 비교 및 `DataOriginTrustTier` 분리 리포트 검증([test_paper_benchmark.py](../tests/test_paper_benchmark.py)).
- **P7-H (장애·오염 방어 및 안전 `WAIT` 폴백):**
  - `FailureCategory`, `PromptInjectionFinding`, `SanitizedEvidenceView`, `FailureAuditRecord`, `ResilientCycleOutcome`, `detect_prompt_injection`, `sanitize_evidence_view`, `evaluate_resilient_paper_cycle`([hardening.py](../src/cryptoquanttrading/core/paper/hardening.py)) 구현.
  - AI 타임아웃, 깨진 JSON, 어댑터 오류, 프롬프트 인젝션, 정책 우회 시도 시 즉시 안전한 `WAIT`(`approved_weight=0`) 폴백과 SHA256 `audit_digest` 기록 검증([test_paper_hardening.py](../tests/test_paper_hardening.py)).

## 2. 검증 결과 (`v0.7.0`)

| 항목 | 실행 명령 | 결과 | 비고 |
|---|---|---|---|
| editable 설치 & 정합성 | `.\.venv\Scripts\python.exe -m pip install -e ".[dev]"` / `pip check` | 통과 | `cryptoquanttrading==0.7.0`, `No broken requirements found.` |
| 바이트코드 컴파일 | `.\.venv\Scripts\python.exe -m compileall -q src` | 통과 | 오류 없음 |
| 전체 자동 테스트 | `$env:CQT_REQUIRE_STORAGE_DEPS="1"; .\.venv\Scripts\python.exe -m pytest -q` | **194 passed, 0 failed, 0 skipped** | Phase 0–6 전체 + Phase 7 신규 테스트(`P7-A` ~ `P7-H`) 및 `core/` AST 순수성 검사 포함 |
| 정적 분석 | `.\.venv\Scripts\python.exe -m ruff check .` | 통과 | `All checks passed!` |
| CLI / 버전 / 상태 | `.\.venv\Scripts\cqt.exe version`, `.\.venv\Scripts\cqt.exe doctor --json` | 통과 | `version: "0.7.0"`, `phase: 7`, `live_trading_enabled: false` |
| 원격 GitHub Actions CI | PR #7 (Ubuntu/Windows × Python 3.12/3.13) | PR 푸시 후 확인 | 커밋 및 푸시 후 CI 4/4 통과 확인 예정 |

## 3. 제한사항 및 Phase 8 전제 조건

- **자율성 Level 2 범위:** 과거 블라인드 리플레이, 실시간 읽기 전용 데이터 기반 포워드 가상매매, AI 전략 선택 및 독립 `RiskGate` 코어·스토리지 계층까지 완료되었으며, 이를 시각화·조작하는 데스크톱 UI(`PySide6` 카탈로그/차트·모의투자·리서치·AI 어시스턴트 패널)는 Phase 8–9 범위입니다.
- **비실거래 및 로컬 우선:** `live_trading_enabled: false`, `simulation_only: True` 계약이 전 계층에서 유지되며, 실계좌 주문 엔드포인트·API 키·자동 실거래 실행 경로는 구현·활성화되지 않았습니다.
