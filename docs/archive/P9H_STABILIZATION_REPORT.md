# CryptoQuantTrading P9-H 안정화 패치 완료 보고서

- **대상 브랜치:** `audit/p9-h-stabilization` (`main` `348610a` 기준 분기)
- **기준 문서:** `CryptoQuantTrading_P9H_AUDIT_2026-11-14.md`
- **보안/원칙 준수:** 실주문 엔드포인트·실거래 API 키 미보유(`live_trading_enabled = false`), 평문 API 키 파일 저장 제거

---

## 패치별 적용 내역 (`P9-H1` ~ `P9-H7`)

| 패치 | 커밋 | 핵심 수정 사항 | 주요 수정 파일 |
|---|---|---|---|
| **P9-H1** | `b31ceb8` | `STRICT_OBSERVED` 미관측 캔들 노출 차단(`GateStepView.latest_bar: Candle \| None`, `current_bar_observed`), `ObservationGate.advance_next()` 단조 시계 유지, `BlindReplaySession` 잠금 거부, `AIStrategyCoordinator` 조기 `WAIT` 기권 | `core/paper/gate.py`, `core/paper/blind_replay.py`, `core/paper/coordinator.py`, `core/paper/hardening.py`, `core/paper/benchmark.py`, `ui/blind_replay_vm.py`, `ui/paper_vm.py`, `tests/test_paper_gate.py` |
| **P9-H2 / H3 / H5** | `bbf41ef` | `ForwardPaperEngine` 관측 이력 복원(`_observed_history`) 및 체크포인트 재시작 후 `STRICT_OBSERVED` 워밍업 보존, `decision_at` 고정으로 지연 배치 체결 소급 차단 및 대기 매수 시그널 `0` 취소, `ForwardPaperEngine` 기본 `RiskGate` 강제(`PaperStepAudit.risk_managed` 구분) 및 UTC 일간 손실 기준선 영속화 | `core/backtest/engine.py`, `core/paper/forward.py`, `core/paper/wallet_runner.py`, `data/paper.py`, `ui/paper_vm.py`, `tests/test_paper_forward.py`, `tests/test_ui_paper_risk.py` |
| **P9-H4** | `8e099d4` | `MacroCockpitViewModel` 스냅샷 조회 키 수정(`snap["id"]`), 예외 삼킴 제거(`logger.warning` + `data_load_error`), `LIVE` / `SNAPSHOT` / `DEMO` 출처 배지 QML 노출, `DEMO` 상태에서 원격 LLM 호출·모의 비중 반영 기본 차단(`allow_demo_data=False`) | `ui/macro_vm.py`, `ui/qml/MacroCockpitView.qml`, `tests/test_macro_cockpit.py` |
| **P9-H6** | `6cbded9` | `LLMConfigStore` 평문 `llm_secret` JSON 저장 제거 및 Windows DPAPI(`.llm_secret.dpapi`) 분리 보관, 과거 평문 설정 자동 마이그레이션·삭제, `CQT_LLM_API_KEY`/`OPENAI_API_KEY`/`GEMINI_API_KEY` 환경변수 최우선 적용, `repr()`·요약 마스킹, `.gitignore` 패턴 추가, 스냅샷 `_streaming_sha256()` 청크 해싱 및 크기 상한 적용 | `adapters/ai/config_store.py`, `storage/snapshots.py`, `.gitignore`, `tests/test_macro_cockpit.py`, `tests/test_snapshot.py` |
| **P9-H7** | (최종 커밋) | `pyproject.toml`, `README.md`, `cli.py`(`"phase": 10`), `docs/API_KEY_SETUP.md` 버전·페이즈·보안 가이드 동기화 및 전체 검증 완료 | `pyproject.toml`, `README.md`, `src/cryptoquanttrading/cli.py`, `tests/test_cli.py`, `docs/API_KEY_SETUP.md`, `docs/P9H_STABILIZATION_REPORT.md` |

---

## 검증 결과

- `CQT_REQUIRE_STORAGE_DEPS=1`, `CQT_REQUIRE_UI_DEPS=1` 환경에서 `pytest -q`: **247 passed** (`30.62s`, 실패 0건, 스킵 0건)
- `ruff check src tests`: **All checks passed**
- `python -m cryptoquanttrading ui --smoke`: 종료 코드 **0**
- `python -m cryptoquanttrading doctor --json`: `"version": "1.0.0"`, `"phase": 10`, `"pyarrow_available": true`, `"duckdb_available": true`, `"pyside6_available": true`, `"live_trading_enabled": false`
