# ADR-0010: Phase 9 — v1.0.0 릴리즈 준비성, 무결성 감사, 확장성 및 오프라인/복구 표준화

## 상태
승인 및 구현 완료 (`v1.0.0`, 2026-11-13)

## 컨텍스트
Phase 8까지 데이터 수집/Parquet 스냅샷, 인과적 백테스트, 성과/예측 평가, AI 리서치 원장, 블라인드 리플레이·모의투자, PySide6/QML 연구 워크스테이션이 모두 구현되었으나, 정식 `v1.0.0` 릴리즈로 출하하기 위해서는 다음 엔지니어링 과제들을 아키텍처 수준에서 완결해야 했습니다.

1. **아키텍처 경계 및 실거래 차단 증빙:** `core/` 계층의 I/O·네트워크·UI 순수성(AST 검사)과 실계좌 주문 경로 부재(`live_trading_enabled: false`)를 단편적 테스트가 아닌 전 파이프라인 E2E 감사로 증명해야 했습니다.
2. **대용량 리플레이의 $O(N^2)$ 병목 제거:** `VirtualExecutionSession` 증분 실행 중 매 바마다 전체 과거 히스토리의 갭 검증과 SMA 전체 슬라이스를 반복하여 `10,000`바 테스트에 `1,567.51s`(약 26분)가 소요되는 병목이 발견되어, `35,040`바(15분봉 1년치) 규모를 UI 프리즈 없이 수용하도록 구조적 최적화가 필요했습니다.
3. **크래시 복구·마이그레이션·오프라인 번들·QML 패키징 보장:** SQLite WAL 중단 복구 멱등성 검증과 더불어, 기존 워크스페이스 백업/마이그레이션, 경로 탈출·심볼릭 링크 차단·SHA-256 검증을 갖춘 오프라인 번들 입출력, 그리고 `qml/components/*.qml` 누락 없는 패키징 검증을 자동화해야 했습니다.
4. **AI 안전 감사·모델 드리프트·공정 OOS 비교 표준화:** 모델 드리프트 발생 시 안전 폴백(`WAIT`), 근거 인용 검증, 6종 AI 안전 공격/장애 벡터 회귀 감사, 그리고 `ai_historical_replay`의 사전학습 누수 위험을 분리한 `Walk-Forward OOS`/`Holdout`/4대 비교군 통합 평가가 필요했습니다.

## 결정

1. **릴리즈 감사 및 운영 계층을 `cryptoquanttrading.release` 패키지로 집약 (`P9-A`~`P9-D`, `P9-G`)**
   - I/O 및 패키징 검증을 담당하는 릴리즈 모듈(`integrity_audit.py`, `recovery.py`, `benchmark.py`, `migration.py`, `manifest.py`)을 `core/` 바깥에 배치하여 `core/` AST 순수성(`85`개 파일, 위반 0건)을 보존합니다.
   - `cqt` CLI에 운영·검수 하위 명령 7종(`verify-recovery`, `migrate`, `offline-export`, `offline-import`, `benchmark`, `sample-workspace`, `release-manifest`)을 추가합니다.
2. **인과적 $O(1)$ 증분 갭 검증 및 슬라이딩 SMA 최적화 (`P9-C`)**
   - [contracts.py](../../src/cryptoquanttrading/core/strategies/contracts.py)에 private `kw_only` 슬롯 `_prevalidated_gaps`와 `Observation._from_verified_sequence`를 도입하고, [engine.py](../../src/cryptoquanttrading/core/backtest/engine.py)의 `VirtualExecutionSession`이 직전 바 대비 신규 바만 인과적으로 검증한 뒤 verified prefix를 재사용하도록 변경합니다.
   - [builtin.py](../../src/cryptoquanttrading/core/strategies/builtin.py)의 `SmaCrossStrategy.evaluate`가 전체 시퀀스가 아닌 필요한 trailing window만 슬라이스하도록 개선하여 결과 동등성(bit-for-bit)을 해치지 않으면서 $O(N^2)$를 $O(N)$으로 전환합니다.
3. **안전한 오프라인 번들 및 QML 패키징 검증 (`P9-D`)**
   - [pyproject.toml](../../pyproject.toml)의 `package-data`에 `"qml/*.qml"`과 `"qml/components/*.qml"`을 명시해 총 `18`개 QML 파일이 wheel/editable 패키지에 포함되도록 보장합니다.
   - [migration.py](../../src/cryptoquanttrading/release/migration.py)의 `export_offline_bundle` / `import_offline_bundle`은 `raw/`, `snapshots/`, SQLite 백업, 설정 파일을 SHA-256 매니페스트와 함께 묶고, 복원 시 경로 탈출(path traversal)·심볼릭 링크를 거부하며 SQLite WAL 사이드카(`-wal`, `-shm`)를 정리합니다.
   - [verify_windows_release.ps1](../../scripts/verify_windows_release.ps1)로 Windows 환경의 설치·컴파일·테스트·UI 스모크·패키징 검수를 일원화합니다.
4. **AST 순수 AI 안전 감사·드리프트 가드 & 공정 OOS 평가 (`P9-E`, `P9-F`)**
   - [ai_audit.py](../../src/cryptoquanttrading/core/paper/ai_audit.py)에 `ModelDriftMonitor.apply_drift_guard`, `verify_forecast_citations`, `run_ai_safety_audit_suite`(6개 안전 벡터 검증)를 `core/` 순수 모듈로 구현하여, 드리프트 또는 인용/스키마 위반·프롬프트 인젝션 시 진입 차단(`WAIT`)을 강제합니다.
   - [evaluation.py](../../src/cryptoquanttrading/core/paper/evaluation.py)의 `build_unified_evaluation_report`에서 Walk-Forward IS/OOS/Holdout과 `buy_and_hold`, `rule_baseline`, `ai_disabled_control`, `ai_historical_replay`, `ai_forward_live_paper`를 거래 비용 및 AI API 비용 차감 후 동일 축으로 비교하며, 산출 불가 지표는 `MetricValue.na`로 정직하게 표기합니다.
5. **SHA-256 릴리즈 매니페스트 및 v1.0.0 공식 승격 (`P9-G`)**
   - [manifest.py](../../src/cryptoquanttrading/release/manifest.py)로 패키징된 소스/QML 파일(`104`개 엔트리)의 SHA-256 체크섬 검증 및 결정론적 `seed_sample_workspace`를 제공하고, 패키지 버전을 `1.0.0`으로 확정합니다.

## 결과
- `10,000`바 백테스트 테스트 소요 시간이 최적화 전 `1,567.51s`에서 최적화 포함 7개 테스트 배치 기준 `12.68s` 수준으로 단축되었으며, `35,040`바(`15m`, 1년치) 전체 파이프라인 벤치마크가 `tracemalloc` 계측 포함 `58.30초`, 최대 메모리 `206,869.33 KiB` (~`202 MiB`), 디스크 `4,830,158 bytes` (`137.85 bytes/bar`), UI 차트 다운샘플링 `480`개 포인트(`144.06ms`) 내에 완료됨을 실측했습니다.
- `core/` AST 순수성(`85`개 파일, 위반 0건), 실거래 차단, QML 리소스(`18`개), AI 안전 감사(`6`개 벡터, 우회 `0`건), 크래시 복구 및 오프라인 마이그레이션이 모두 자동화된 테스트와 CLI 검증 하에 유지됩니다.
- 모든 `v1.0.0` 실행 및 검증 결과는 여전히 시뮬레이션 전용(`live_trading_enabled: false`, `simulation_only: true`) 경계 안에서만 동작한다는 전제를 가집니다.
