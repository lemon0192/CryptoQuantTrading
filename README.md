# CryptoQuantTrading (`v1.0.0`)

로컬 우선(Local-First) 암호화폐 퀀트 트레이딩 **연구·백테스트·AI 컨텍스트 검증·모의투자(Paper Trading) 워크스테이션**입니다.  
실거래 주문 API 연동 및 자동 매매를 **구조적으로 완전히 차단**(`live_trading_enabled = false`)한 상태에서, 미래 정보 누출(Lookahead Bias) 없는 시계열 데이터 수집·스냅샷 검증·T+1 체결 백테스트·AI 안전 가드레일·**FastAPI + React/TypeScript 로컬 웹 워크스테이션(`http://127.0.0.1:8765`)**을 제공합니다.

> [!IMPORTANT]
> 본 소프트웨어는 **연구 및 모의 실행 전용**입니다. 바이낸스/바이빗 등의 **실주문 엔드포인트, 실거래 API 키 저장, 자동 실주문 기능은 의도적으로 존재하지 않으며**, 투자 조언이나 수익을 보장하지 않습니다.

---

## 주요 특징

- **엄격한 아키텍처 분리 (`core/` AST 순수성):** 핵심 백테스트·지표·전략·리스크 게이트 로직(`cryptoquanttrading.core`)은 네트워크·DB·GUI/웹 프레임워크·파일 I/O를 일절 import하지 않습니다.
- **불변 데이터 카탈로그 & Point-in-Time 경계:** Bybit 공개 캔들 API(GET 전용) 수집 → SQLite WAL + PyArrow Parquet 스냅샷(SHA256 무결성 검증) → DuckDB 조회 → `STRICT_OBSERVED` / `THEORETICAL_RECONSTRUCTION` 가용성 분리.
- **T+1 현물 Long/Flat 실행 & 원장 정밀도:** `Decimal` 기반 정산, 수수료·슬리피지·최소주문금액·수량 스텝 반영, 사후 데이터 스파이크에도 과거 시그널 불변성(Lookahead Invariance) 보장.
- **블라인드 리플레이 & 독립 RiskGate:** 미래 봉/Y축 스케일 차단(`ObservationGate`), 예측 잠금 전 결과 공개 금지, 프롬프트 인젝션 격리·모델 드리프트(`Brier`/ECE) 감지 시 안전 `WAIT` 강등.
- **로컬 웹 워크스테이션 UI (`cqt ui`):** 한국어 중심 연구 웹 UI — **6개 작업 탭(데이터·백테스트·차트·리서치·블라인드 리플레이·모의투자 & 리스크)**과 **매크로 인텔리전스 콕핏 & Multi-LLM AI 참모** 별도 모드를 제공하며, `127.0.0.1` 루프백 전용 바인딩·WebSocket 비동기 작업·Lightweight Charts 캔들/에쿼티/낙폭 차트·쓰기 전용(Write-only) API 키 저장을 지원합니다.
- **포터블 오프라인 번들 & 크래시 복구:** 네트워크가 없는 PC로 스냅샷·설정·DB를 무결성 검증과 함께 이전할 수 있는 `offline-export` / `offline-import` 지원.

---

## 요구 사항 및 설치

- **OS:** Windows 11 / Linux (x86_64)
- **Python:** 3.12 이상 (3.12 / 3.13 지원)
- **Node.js:** 22 LTS (웹 프론트엔드 빌드 및 테스트 시)

```bash
# 가상환경 생성 및 활성화 (Linux/macOS 기준; Windows PowerShell은 .venv\Scripts\Activate.ps1)
python -m venv .venv
source .venv/bin/activate

# 웹 정적 에셋 빌드 (src/cryptoquanttrading/web/static/ 생성)
cd web && npm ci && npm run build && cd ..

# 코어 + 스토리지 + 웹 UI 서버 + 개발 도구 설치
pip install -e ".[dev]"
```

환경 점검 (파일을 생성하지 않는 읽기 전용 진단):

```bash
cqt version
cqt doctor --json
```

---

## 빠른 시작 (Quick Start)

### 1. 오프라인 샘플 워크스페이스 생성 및 웹 UI 실행

외부 네트워크 연결 없이 결정적(deterministic) 샘플 캔들과 검증된 Parquet 스냅샷을 즉시 생성하고 로컬 웹 워크스테이션(`http://127.0.0.1:8765`)을 열 수 있습니다.

```bash
cqt sample-workspace --bars 120 --json
cqt ui
```

주요 옵션:
- `cqt ui --port 8765` — `127.0.0.1` 바인딩 포트 지정
- `cqt ui --no-browser` — 기본 브라우저 자동 실행 비활성화
- `cqt ui --smoke` — 로컬 서버 기동·헬스체크 검증 후 즉시 정상 종료

### 2. CLI 연구 파이프라인 실행

```bash
# 1) 워크스페이스 초기화
cqt init --json

# 2) Bybit 공개 OHLCV 수집 및 불변 스냅샷 생성 (UTC 명시 필수)
cqt collect --symbol BTCUSDT --timeframe 1h --start 2025-01-01 --end 2025-01-10 --json

# 3) 스냅샷 목록 및 DuckDB 조회
cqt snapshots --json
cqt query-snapshot <snapshot_id> --limit 20 --json

# 4) 포인트인타임 시그널 / 백테스트 / 성과 리포트
cqt signal <snapshot_id> --strategy sma_cross --param fast_period=10 --param slow_period=30 --json
cqt backtest <snapshot_id> --strategy sma_cross --param fast_period=10 --param slow_period=30 --json
cqt report <snapshot_id> --strategy sma_cross --param fast_period=10 --param slow_period=30 --stress --out-dir ./reports --json
```

### 3. 운영·복구·이식·벤치마크 명령어

```bash
# 크래시 고아 임시파일 정리 및 SQLite WAL/Parquet SHA256/Paper 체크포인트 감사
cqt verify-recovery --json

# 기존 워크스페이스 비파괴 백업 및 스키마 마이그레이션 (멱등 실행)
cqt migrate --json

# 오프라인 포터블 번들 내보내기 / 다른 PC에서 가져오기
cqt offline-export ./portable_bundle.zip --json
cqt offline-import ./portable_bundle.zip --json

# CPU/RAM/디스크/차트 다운샘플링 성능 벤치마크 (예: 1년치 15분봉 35,040바)
cqt benchmark --bars 35040 --timeframe 15m --out-dir ./bench_out --json

# 소스/웹 정적 리소스 SHA256 릴리즈 매니페스트 생성 및 변조 검증
cqt release-manifest --out-file ./release_manifest.json --json
cqt release-manifest --verify ./release_manifest.json --json
```

---

## 문서 안내

- [사용자 매뉴얼 (USER_GUIDE.md)](docs/USER_GUIDE.md)
- [가정 및 한계 (ASSUMPTIONS_AND_LIMITATIONS.md)](docs/ASSUMPTIONS_AND_LIMITATIONS.md)
- [아키텍처 문서 (ARCHITECTURE.md)](docs/ARCHITECTURE.md)
- [백테스트 명세 (BACKTEST_SPEC.md)](docs/BACKTEST_SPEC.md)
- [데이터 계약 (DATA_CONTRACT.md)](docs/DATA_CONTRACT.md)
- [개발 로드맵 (ROADMAP.md)](docs/ROADMAP.md)
- [Phase 9 승인 보고서 (PHASE9_ACCEPTANCE.md)](docs/PHASE9_ACCEPTANCE.md)
- [P9-H 안정화 패치 보고서 (P9H_STABILIZATION_REPORT.md)](docs/P9H_STABILIZATION_REPORT.md)
- [LLM API 키 설정 가이드 (API_KEY_SETUP.md)](docs/API_KEY_SETUP.md)
- [v1.0.0 릴리즈 노트 (RELEASE_NOTES_v1.0.0.md)](docs/RELEASE_NOTES_v1.0.0.md)
- [ADR-0010: Phase 9 v1.0.0 릴리즈 준비 (0010-phase9-v1-release-readiness.md)](docs/decisions/0010-phase9-v1-release-readiness.md)
- [ADR-0011: FastAPI + React/TypeScript 로컬 웹 워크스테이션 전환 (0011-web-ui-fastapi-react.md)](docs/decisions/0011-web-ui-fastapi-react.md)
