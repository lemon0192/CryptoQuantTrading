# CryptoQuantTrading v1.0.0 사용자 가이드

> [!CAUTION]
> **시뮬레이션 전용 소프트웨어 (Simulation-Only Notice)**
> CryptoQuantTrading v1.0.0은 **실거래(Live Trading)가 원천 비활성화(`live_trading_enabled: false`, `simulation_only: true`)** 된 연구·백테스트·모의투자(Paper Forward) 전용 플랫폼입니다. 실제 거래소 API 키 입력, 실계좌 주문 전송, 자동매매 실행 기능은 포함되어 있지 않습니다. 본 문서의 모든 예시와 지표는 연구 및 교육 목적이며 투자 조언이 아닙니다.

---

## 1. 시스템 요구사항 및 설치

### 권장 환경
- **Python**: `3.12` 또는 `3.13` (로컬 개발 환경에서는 `3.14.10`에서도 검증됨)
- **운영체제**: Windows 11 / Ubuntu Linux
- **핵심 패키지**: PySide6(Qt Quick / QML), DuckDB, PyArrow / Parquet, SQLite(WAL 모드)

### 소스 설치 및 환경 진단
저장소 루트(`F:\QuantTrading`)에서 가상환경을 활성화한 뒤 개발/UI 의존성을 포함하여 설치합니다.

```powershell
# Windows PowerShell 기준
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev,ui]"

# 버전 및 환경 자가진단
cqt version
cqt doctor --json
```

Linux/macOS 또는 헤드리스 CI 환경에서 Qt UI 스모크 테스트를 실행할 때는 오프스크린 플랫폼 변수를 지정합니다.

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
cqt ui --smoke
```

> [!TIP]
> 패키지 콘솔 엔트리포인트 `cqt` 외에 `python -m cryptoquanttrading.cli`로도 동일하게 실행할 수 있습니다. 각 하위 명령의 전체 옵션은 `cqt <하위명령> --help`로 확인하세요.

---

## 2. 빠른 시작 (Quick Start)

### 2-1. 빈 워크스페이스 초기화 또는 샘플 워크스페이스 생성
처음 시작할 때는 결정론적 샘플 데이터가 포함된 워크스페이스를 생성해 바로 UI와 백테스트를 체험할 수 있습니다.

```powershell
# 샘플 워크스페이스 생성 (옵션은 cqt sample-workspace --help 참조)
cqt sample-workspace

# 또는 빈 워크스페이스만 초기화
cqt init
```

생성된 워크스페이스 디렉터리에는 다음 파일들이 구성됩니다.

| 경로 / 파일 | 역할 |
|---|---|
| `catalog.sqlite3` | 수집 작업, 심볼 메타데이터, 데이터셋 버전(Snapshot ID) 카탈로그 |
| `paper_trading.sqlite3` | 모의투자 지갑, 주문, 체결, 포지션, 리스크 게이트 상태(SQLite WAL) |
| `research_ledger.sqlite3` | AI 리서치 근거(Evidence Ledger), 실험 기록, 모델 드리프트 이력 |
| `snapshots/**/*.parquet` | 분석·백테스트용 불변(Immutable) Parquet 스냅샷 |
| `raw/**/*` | 원본 시세 데이터 보관 영역 |
| `ui_settings.json` | 테마, 탭, 차트 뷰포트, 사용자 UI 설정 |
| `workspace_meta.json` | 워크스페이스 스키마 버전 및 메타데이터 |

### 2-2. 데스크톱 UI 실행
```powershell
cqt ui
```

---

## 3. PySide6 / QML 데스크톱 인터페이스 안내

CryptoQuantTrading v1.0.0 UI는 6개의 전문 작업 탭과 3종의 테마(`DARK_SLATE`, `LIGHT`, `HIGH_CONTRAST`), 그리고 10종의 공용 QML 컴포넌트(`CqtButton`, `CqtCard`, `CqtMetricTile`, `CqtTag`, `StateBanner` 등)로 구성되어 있습니다.

### 6개 주요 탭 및 단축키

| 단축키 | 탭 식별자 | 화면 및 주요 기능 |
|---|---|---|
| `Ctrl+1` | **데이터 카탈로그 (`DATA_CATALOG`)** | 수집된 심볼/타임프레임 조회, 결측·갭·이상치 데이터 품질 점검, Parquet 스냅샷 빌드 |
| `Ctrl+2` | **백테스트 (`BACKTEST`)** | 전략 선택(`BuyAndHoldStrategy`, `SmaCrossStrategy` 등), 거래 비용·슬리피지 스트레스 시나리오 실행, OOS/워크포워드 검증 |
| `Ctrl+3` | **차트 (`CHARTS`)** | 고성능 다운샘플링 뷰포트(`max_chart_bars=480` 기본), 캔들(`RenderCandle`), 매매 마커(`RenderMarker`), 에쿼티 커브 시각화 |
| `Ctrl+4` | **리서치 (`RESEARCH`)** | 근거 원장(`EvidenceLedger`) 기반 가설 검증, 인용 검증(`verify_forecast_citations`), `HISTORICAL_REPLAY` vs `FORWARD_LIVE_PAPER` 분리 비교 |
| `Ctrl+5` | **블라인드 리플레이 (`BLIND_REPLAY`)** | 미래 데이터 누수 방지 블라인드 잠금 구간에서의 예측 기록, Brier Skill Score(BSS) 등 예측 정확도 평가 |
| `Ctrl+6` | **모의투자 & 리스크 (`PAPER_RISK`)** | 실시간 모의투자 지갑 상태, 모델 드리프트 모니터(`ModelDriftMonitor`), 킬 스위치/일일 손실 한도/AI 장애 시 `WAIT` 안전 폴백 확인 |

> [!NOTE]
> 대용량 차트 렌더링 시 UI 프리즈를 방지하기 위해 `ChartFrame`은 전체 바(예: `35,040`바)를 직접 그리지 않고 뷰포트 한도(`480`개 캔들 및 에쿼티 포인트)로 다운샘플링하여 전달합니다.

---

## 4. 주요 CLI 명령어 레퍼런스

### 데이터 수집 · 품질 · 스냅샷
- `cqt collect` — 시세 데이터를 수집하여 저장소에 적재합니다.
- `cqt quality` — 타임스탬프 정렬, 갭(Gap), 중복 등 데이터 계약(`DATA_CONTRACT`) 무결성을 검사합니다.
- `cqt snapshots` — 생성된 불변 Parquet 스냅샷 목록을 조회합니다.
- `cqt query-snapshot` — DuckDB 기반으로 스냅샷 구간(`1 <= limit <= 1000`)을 빠르게 질의합니다.

### 전략 · 시그널 · 백테스트 · 리포트
- `cqt strategies` — 등록된 내장 전략 목록을 출력합니다.
- `cqt signal` — 지정 스냅샷 시점에서의 인과적(Causal) 시그널을 계산합니다.
- `cqt backtest` — `VirtualExecutionSession` 기반 T+1 시가 체결 및 비용 반영 백테스트를 실행합니다.
- `cqt report` — 비용 스트레스 테스트, 비교군(Buy & Hold, 단순 규칙, AI 비활성 대조군), 예측 평가를 통합 리포트로 출력합니다.

### v1.0.0 운영 · 복구 · 벤치마크 · 무결성 명령어
- `cqt verify-recovery` — SQLite WAL 크래시 복구 및 멱등성(Idempotency) 불변식을 점검합니다.
- `cqt migrate` — 기존 워크스페이스를 백업한 뒤 최신 v1.0.0 스키마 및 설정 포맷으로 안전하게 마이그레이션합니다.
- `cqt offline-export` — `raw/`, `snapshots/`, SQLite 백업, 설정 파일을 SHA-256 체크섬이 포함된 오프라인 번들로 내보냅니다.
- `cqt offline-import` — 오프라인 번들의 경로 탈출(Traversal)·심볼릭 링크·SHA-256 무결성을 검증하고 WAL 사이드카를 정리한 뒤 복원합니다.
- `cqt benchmark` — 대용량 데이터 파이프라인 성능을 단계별로 측정합니다.
  ```powershell
  cqt benchmark --bars 35040 --timeframe 15m --json
  ```
- `cqt sample-workspace` — 시연 및 검증용 샘플 워크스페이스를 생성합니다.
- `cqt release-manifest` — 패키징된 코드·QML 리소스(`18`개 QML 파일 포함)의 SHA-256 릴리즈 매니페스트를 생성/검증합니다.
  ```powershell
  cqt release-manifest --json
  ```

---

## 5. 문제 해결 (Troubleshooting)

1. **`cqt ui` 실행 시 Qt 플랫폼 플러그인 오류가 발생하는 경우**
   - 원격 SSH나 CI·서버 환경에서는 디스플레이 서버가 없어 오류가 날 수 있습니다. 헤드리스 스모크 테스트에는 `$env:QT_QPA_PLATFORM = "offscreen"`(Windows) 또는 `QT_QPA_PLATFORM=offscreen`(Linux)을 설정하세요.
2. **예전 버전 워크스페이스를 열 때 스키마 불일치가 발생하는 경우**
   - `cqt migrate`를 실행하면 자동 백업(`WorkspaceBackupReport`)을 먼저 생성한 뒤 스키마와 설정을 v1.0.0 기준으로 마이그레이션합니다.
3. **데이터 갭이나 외부 데이터/AI 응답 장애로 모의투자 주문이 중단된 경우**
   - 이는 설계된 안전 동작(`WAIT` 상태 전환 및 `STRICT_OBSERVED` 가드)입니다. `cqt quality` 및 `cqt verify-recovery`로 데이터 무결성과 지갑 복구 상태를 먼저 점검하세요.
4. **패키지 설치 후 QML 화면이 빈 화면으로 보이는 경우**
   - `cqt doctor --json` 및 `cqt release-manifest --json`으로 `src/cryptoquanttrading/ui/qml/*.qml` 및 `components/*.qml`(총 18개 파일) 패키징 상태를 확인하세요.
