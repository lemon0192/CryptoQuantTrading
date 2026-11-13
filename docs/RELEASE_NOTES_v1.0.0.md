# CryptoQuantTrading v1.0.0 — 정식 릴리즈 노트 (Phase 9 Release Readiness)

> **시뮬레이션 전용 소프트웨어 (`live_trading_enabled: false`, `simulation_only: true`)**
> `v1.0.0`은 연구·백테스트·모의투자 전용 정식 릴리즈입니다. 실거래 API 키, 실계좌 주문 전송 및 브로커 실행 코드는 포함되지 않습니다.

---

## 주요 신규 구현 및 개선 내역 (`P9-A` ~ `P9-G`)

### 1. 통합 무결성·순수성·실거래 차단 감사 (`P9-A`)
- [integrity_audit.py](../src/cryptoquanttrading/release/integrity_audit.py) 기반 전체 파이프라인 E2E 감사(`run_end_to_end_pipeline_audit`, `DeterministicBatchSource`, `build_deterministic_candles`)를 구축했습니다.
- `core/` 계층 AST 정적 분석(`85`개 파일, 위반 0건)으로 네트워크/DB/UI 의존성 침투와 실거래 주문 경로 부재를 검증합니다.

### 2. SQLite WAL 크래시 복구 및 멱등성 검증 (`P9-B`)
- [recovery.py](../src/cryptoquanttrading/release/recovery.py) 및 [test_p9_crash_recovery.py](../tests/test_p9_crash_recovery.py)를 통해 중단·크래시 후 SQLite WAL 지갑/주문/체결 상태 복구와 멱등 재실행 불변식을 검증했습니다.

### 3. $O(N^2)$ 리플레이 병목 해소 및 1년치(35,040바) 성능 벤치마크 (`P9-C`)
- [contracts.py](../src/cryptoquanttrading/core/strategies/contracts.py) (`Observation._from_verified_sequence`, `_prevalidated_gaps`), [engine.py](../src/cryptoquanttrading/core/backtest/engine.py) (`VirtualExecutionSession` 증분 검증), [builtin.py](../src/cryptoquanttrading/core/strategies/builtin.py) (`SmaCrossStrategy.evaluate` 슬라이딩 윈도우)를 최적화하여 백테스트 리플레이 복잡도를 $O(N)$으로 개선했습니다.
  - 기존 `10,000`바 백테스트 테스트 `1,567.51초` → 최적화 후 7개 테스트 배치 포함 `12.68초` 수준으로 단축
- [benchmark.py](../src/cryptoquanttrading/release/benchmark.py) (`run_scale_benchmark`) 기준 **`35,040`바(`15m` 1년치)** 실측 결과 (Windows 11 / Python `3.14.10` / 14 CPU, `tracemalloc` 활성):
  - 전체 파이프라인: `58,302.281 ms` (`58.30초`), 최대 메모리 `206,869.33 KiB`
  - 저장소 용량: 총 `4,830,158 bytes` (`137.85 bytes/bar`, SQLite `3,854,336 bytes` · Parquet `659,183 bytes`)
  - UI 차트 다운샘플링: `35,040`바 → `480` 캔들 / `480` 에쿼티 포인트 `144.057 ms` 처리 (UI 프리즈 방지)

### 4. 워크스페이스 마이그레이션, 오프라인 번들 및 QML 패키징 검증 (`P9-D`)
- [migration.py](../src/cryptoquanttrading/release/migration.py)에 `backup_workspace`, `migrate_workspace`, `export_offline_bundle`, `import_offline_bundle`, `verify_packaged_qml_resources`를 구현했습니다.
- 오프라인 번들은 `raw/`, `snapshots/`, SQLite 백업, 설정 파일(`ui_settings.json`, `workspace_meta.json`)을 패키징하며, 복원 시 경로 탈출(Path Traversal)·심볼릭 링크를 차단하고 SHA-256 검증 및 SQLite WAL 사이드카(`-wal`, `-shm`) 정리를 수행합니다.
- [pyproject.toml](../pyproject.toml)의 `package-data`에 `"qml/components/*.qml"`을 명시해 총 `18`개 QML 파일이 누락 없이 패키징되도록 수정했으며, [verify_windows_release.ps1](../scripts/verify_windows_release.ps1) Windows 검증 스크립트를 추가했습니다.

### 5. AI 안전 감사(6벡터) · 모델 드리프트 가드 · 인용 검증 (`P9-E`)
- AST 순수 모듈 [ai_audit.py](../src/cryptoquanttrading/core/paper/ai_audit.py)에 `ModelDriftMonitor` (`apply_drift_guard`), `verify_forecast_citations`, `run_ai_safety_audit_suite`를 구현했습니다.
- 스키마 우회, 타임아웃, 근거 부재, 허위 인용, 모델 드리프트, 프롬프트 인젝션 등 `6`종 공격/장애 벡터에서 우회 `0`건 및 안전한 `WAIT` 폴백을 검증했습니다.

### 6. Walk-Forward OOS · Holdout · 4대 비교군 통합 공정 평가 (`P9-F`)
- AST 순수 모듈 [evaluation.py](../src/cryptoquanttrading/core/paper/evaluation.py)의 `build_unified_evaluation_report`로 Walk-Forward IS/OOS/Holdout 성과와 `buy_and_hold`, `rule_baseline`, `ai_disabled_control`, `ai_historical_replay`, `ai_forward_live_paper`를 거래 비용 및 AI API 비용 차감 후 동일 기준으로 비교하며, 산출 불가 지표는 `MetricValue.na` 사유와 함께 정직하게 표기합니다.

### 7. 운영 CLI 확장, SHA-256 릴리즈 매니페스트 & 공식 문서 (`P9-G`)
- [cli.py](../src/cryptoquanttrading/cli.py)에 운영 CLI 7종(`verify-recovery`, `migrate`, `offline-export`, `offline-import`, `benchmark`, `sample-workspace`, `release-manifest`)과 `python -m cryptoquanttrading.cli` 엔트리포인트를 추가하고 버전을 `1.0.0`으로 승격했습니다.
- [manifest.py](../src/cryptoquanttrading/release/manifest.py)로 패키징 산출물 SHA-256 릴리즈 매니페스트(`generate_release_manifest`, `verify_release_manifest`) 및 샘플 워크스페이스 생성기(`seed_sample_workspace`)를 제공합니다.
- 한국어 공식 문서 [사용자 가이드](./USER_GUIDE.md), [가정 및 한계](./ASSUMPTIONS_AND_LIMITATIONS.md), [PHASE9 검수 기록](./PHASE9_ACCEPTANCE.md), [ADR-0010](./decisions/0010-phase9-v1-release-readiness.md)을 완비했습니다.
