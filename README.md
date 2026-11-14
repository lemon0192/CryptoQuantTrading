# CryptoQuantTrading (`v1.0.0`)

로컬 우선(Local-First) 암호화폐 퀀트 트레이딩 **연구·백테스트·AI 컨텍스트 검증·모의투자(Paper Trading) 워크스테이션**입니다.  
실거래 주문 API 연동 및 자동 매매를 **구조적으로 완전히 차단**(`live_trading_enabled = false`)한 상태에서, 미래 정보 누출(Lookahead Bias) 없는 시계열 데이터 수집·스냅샷 검증·T+1 체결 백테스트·AI 안전 가드레일·PySide6/QML GPU 차트 UI를 제공합니다.

> [!IMPORTANT]
> 본 소프트웨어는 **연구 및 모의 실행 전용**입니다. 바이낸스/바이빗 등의 **실주문 엔드포인트, 실거래 API 키 저장, 자동 실주문 기능은 의도적으로 존재하지 않으며**, 투자 조언이나 수익을 보장하지 않습니다.

---

## 주요 특징

- **엄격한 아키텍처 분리 (`core/` AST 순수성):** 핵심 백테스트·지표·전략·리스크 게이트 로직(`cryptoquanttrading.core`)은 네트워크·DB·GUI·파일 I/O를 일절 import하지 않습니다.
- **불변 데이터 카탈로그 & Point-in-Time 경계:** Bybit 공개 캔들 API(GET 전용) 수집 → SQLite WAL + PyArrow Parquet 스냅샷(SHA256 무결성 검증) → DuckDB 조회 → `STRICT_OBSERVED` / `THEORETICAL_RECONSTRUCTION` 가용성 분리.
- **T+1 현물 Long/Flat 실행 & 원장 정밀도:** `Decimal` 기반 정산, 수수료·슬리피지·최소주문금액·수량 스텝 반영, 사후 데이터 스파이크에도 과거 시그널 불변성(Lookahead Invariance) 보장.
- **블라인드 리플레이 & 독립 RiskGate:** 미래 봉/Y축 스케일 차단(`ObservationGate`), 예측 잠금 전 결과 공개 금지, 프롬프트 인젝션 격리·모델 드리프트(`Brier`/ECE) 감지 시 안전 `WAIT` 강등.
- **PySide6/QML 데스크톱 UI (`cqt ui`):** 한국어 친화적 연구 UI — Phase 10 **매크로 인텔리전스 콕핏 & Multi-LLM AI 참모**(기본 화면)와 고급 연구 탭(데이터/스냅샷, 백테스트, 차트/비교, 리서치, 블라인드 리플레이, 모의실행/리스크), 워커 스레드 격리, OHLC/LTTB 다운샘플링 + GPU SceneGraph 렌더링, `LIVE` / `SNAPSHOT` / `DEMO` 시세 출처 배지 및 Windows DPAPI API 키 보호.
- **포터블 오프라인 번들 & 크래시 복구:** 네트워크가 없는 PC로 스냅샷·설정·DB를 무결성 검증과 함께 이전할 수 있는 `offline-export` / `offline-import` 지원.

---

## 요구 사항 및 설치

- **OS:** Windows 11 / Linux (x86_64)
- **Python:** 3.12 이상 (3.12 / 3.13 / 3.14 지원)

```powershell
# 가상환경 생성 및 활성화 (Windows PowerShell)
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 코어 + 스토리지 + 개발/테스트 도구 + Desktop UI 전체 설치
pip install -e ".[dev,ui]"
```

환경 점검 (파일을 생성하지 않는 읽기 전용 진단):

```powershell
cqt version
cqt doctor --json
```

---

## 빠른 시작 (Quick Start)

### 1. 오프라인 샘플 워크스페이스 생성 및 UI 실행

외부 네트워크 연결 없이 결정적(deterministic) 샘플 캔들과 검증된 Parquet 스냅샷을 즉시 생성하고 데스크톱 앱을 열 수 있습니다.

```powershell
cqt sample-workspace --bars 120 --json
cqt ui
```

### 2. CLI 연구 파이프라인 실행

```powershell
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

```powershell
# 크래시 고아 임시파일 정리 및 SQLite WAL/Parquet SHA256/Paper 체크포인트 감사
cqt verify-recovery --json

# 기존 워크스페이스 비파괴 백업 및 스키마 마이그레이션 (멱등 실행)
cqt migrate --json

# 오프라인 포터블 번들 내보내기 / 다른 PC에서 가져오기
cqt offline-export .\portable_bundle.zip --json
cqt offline-import .\portable_bundle.zip --json

# CPU/RAM/디스크/차트 다운샘플링 성능 벤치마크 (예: 1년치 15분봉 35,040바)
cqt benchmark --bars 35040 --timeframe 15m --out-dir .\bench_out --json

# 소스/QML SHA256 릴리즈 매니페스트 생성 및 변조 검증
cqt release-manifest --out-file .\release_manifest.json --json
cqt release-manifest --verify .\release_manifest.json --json
```

---

## 문서 안내

- [사용자 매뉴얼 (USER_GUIDE.md)](file:///F:/QuantTrading/docs/USER_GUIDE.md)
- [가정 및 한계 (ASSUMPTIONS_AND_LIMITATIONS.md)](file:///F:/QuantTrading/docs/ASSUMPTIONS_AND_LIMITATIONS.md)
- [아키텍처 문서 (ARCHITECTURE.md)](file:///F:/QuantTrading/docs/ARCHITECTURE.md)
- [백테스트 명세 (BACKTEST_SPEC.md)](file:///F:/QuantTrading/docs/BACKTEST_SPEC.md)
- [데이터 계약 (DATA_CONTRACT.md)](file:///F:/QuantTrading/docs/DATA_CONTRACT.md)
- [개발 로드맵 (ROADMAP.md)](file:///F:/QuantTrading/docs/ROADMAP.md)
- [Phase 9 승인 보고서 (PHASE9_ACCEPTANCE.md)](file:///F:/QuantTrading/docs/PHASE9_ACCEPTANCE.md)
- [P9-H 안정화 패치 보고서 (P9H_STABILIZATION_REPORT.md)](file:///F:/QuantTrading/docs/P9H_STABILIZATION_REPORT.md)
- [LLM API 키 설정 가이드 (API_KEY_SETUP.md)](file:///F:/QuantTrading/docs/API_KEY_SETUP.md)
- [v1.0.0 릴리즈 노트 (RELEASE_NOTES_v1.0.0.md)](file:///F:/QuantTrading/docs/RELEASE_NOTES_v1.0.0.md)
- [ADR-0010: Phase 9 v1.0.0 릴리즈 준비 (0010-phase9-v1-release-readiness.md)](file:///F:/QuantTrading/docs/decisions/0010-phase9-v1-release-readiness.md)
