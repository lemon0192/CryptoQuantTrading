# CryptoQuantTrading v1.0.0 사용자 가이드

> [!CAUTION]
> **시뮬레이션 전용 소프트웨어 (Simulation-Only Notice)**
> CryptoQuantTrading v1.0.0은 **실거래(Live Trading)가 원천 비활성화(`live_trading_enabled: false`, `simulation_only: true`)** 된 연구·백테스트·모의투자(Paper Forward) 전용 플랫폼입니다. 실제 거래소 API 키 입력, 실계좌 주문 전송, 자동매매 실행 기능은 포함되어 있지 않습니다. 본 문서의 모든 예시와 지표는 연구 및 교육 목적이며 투자 조언이 아닙니다.

---

## 1. 시스템 요구사항 및 설치

### 권장 환경
- **Python**: `3.12` 또는 `3.13`
- **Node.js**: `22 LTS` (프론트엔드 소스에서 정적 번들을 빌드할 때 필요)
- **운영체제**: Windows 11 / Ubuntu Linux / macOS
- **핵심 패키지**: FastAPI + Uvicorn(로컬 웹 워크스테이션 서버), React + TypeScript + Lightweight Charts(프론트엔드), DuckDB, PyArrow / Parquet, SQLite(WAL 모드)

### 소스 설치 및 환경 진단
저장소 루트에서 웹 정적 리소스를 빌드하고 Python 가상환경에 개발 의존성을 포함해 설치합니다.

```bash
# 1) 프론트엔드 빌드 (src/cryptoquanttrading/web/static/ 생성)
cd web
npm ci
npm run build
cd ..

# 2) Python 가상환경 및 패키지 설치
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

# 3) 버전 및 환경 자가진단
cqt version
cqt doctor --json
```

로컬 웹 서버 기동 및 헬스 스모크 테스트는 다음 명령으로 실행합니다.

```bash
cqt ui --smoke
```

> [!TIP]
> 패키지 콘솔 엔트리포인트 `cqt` 외에 `python -m cryptoquanttrading.cli`로도 동일하게 실행할 수 있습니다. 각 하위 명령의 전체 옵션은 `cqt <하위명령> --help`로 확인하세요.

---

## 2. 빠른 시작 (Quick Start)

### 2-1. 빈 워크스페이스 초기화 또는 샘플 워크스페이스 생성
처음 시작할 때는 결정론적 샘플 데이터가 포함된 워크스페이스를 생성해 바로 웹 UI와 백테스트를 체험할 수 있습니다.

```bash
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
| `ui_settings.json` | 테마, 탭, 차트 뷰포트, 접근성 설정 |
| `llm_provider_config.json` / `.llm_secret.dpapi` | AI 제공자 메타데이터 및 보호 저장된 LLM API 키 |
| `workspace_meta.json` | 워크스페이스 스키마 버전 및 메타데이터 |

### 2-2. 로컬 웹 워크스테이션 UI 실행
```bash
cqt ui
```
- 로컬 호스트 루프백(`127.0.0.1:8765`)에만 바인딩되어 외부 네트워크 접근이 차단됩니다.
- `--port <포트>`로 포트를 바꿀 수 있으며, `--no-browser`를 주면 브라우저를 자동으로 열지 않습니다.

---

## 3. FastAPI + React/TypeScript 웹 워크스테이션 안내

CryptoQuantTrading 웹 UI는 **6개의 전문 작업 탭**과 별도 모드로 전환되는 **매크로 콕핏(Macro Cockpit)**, 4종의 테마(`dark_slate`, `light`, `beige`, `high_contrast`), 그리고 화면·접근성 설정 모달(글꼴 크기 배율, 고대비, 모션 축소)을 제공합니다.

### 6개 주요 탭 및 단축키 + 매크로 콕핏

| 단축키 / 경로 | 화면 | 주요 기능 |
|---|---|---|
| `Ctrl+1` (`/catalog`) | **① 데이터 카탈로그** | 심볼/타임프레임별 공개 시세 수집, 결측·갭·이상치 데이터 품질 점검, 불변 Parquet 스냅샷 생성 및 미리보기 |
| `Ctrl+2` (`/backtest`) | **② 백테스트** | 전략별 한글 숫자 입력 폼(`sma_cross`, `donchian_breakout`, `buy_and_hold` 등), T+1 체결/수수료·슬리피지 반영 백테스트, 진행률 및 작업 취소 |
| `Ctrl+3` (`/charts`) | **③ 차트 · 비교** | 뷰포트 다운샘플링(`max_chart_bars=480`) 기반 캔들/에쿼티/낙폭 인터랙티브 차트, 다중 실행 비교 및 조건 불일치 경고 |
| `Ctrl+4` (`/research`) | **④ 리서치** | 근거 원장(`EvidenceLedger`) 사실/루머 격리 패널, 시나리오 3분면 분석, 가설 수정 이력, JSON/CSV 보고서 내보내기 |
| `Ctrl+5` (`/blind-replay`) | **⑤ 블라인드 리플레이** | 미래 봉 및 Y축 스케일 누수 차단(`ObservationGate`), 예측 잠금(`lock`) 전 다음 봉 공개 차단, 사후 봉인 및 점수표 |
| `Ctrl+6` (`/paper-risk`) | **⑥ 모의투자 · 리스크** | 3종 판단 모드(`rule_only`, `hybrid`, `ai_advisory`), 모의투자 지갑/감사 로그, 비상 정지 및 피드 장애 폴백(`WAIT`) 시뮬레이션 |
| 상단 버튼 (`/cockpit`) | **매크로 콕핏** | 글로벌 컨텍스트 전환, 거시 도메인 가중치 조절, 사실/루머 피드 필터링, AI 참모 질의, 쓰기 전용(Write-only) LLM API 키 설정 |

> [!NOTE]
> 대용량 차트 렌더링 시 브라우저 프리즈를 방지하기 위해 서버는 전체 바를 한 번에 넘기지 않고 뷰포트 윈도우 단위 다운샘플링(`480`개 캔들 및 에쿼티 포인트)으로 제공합니다.

---

## 4. 주요 CLI 명령어 레퍼런스

### 웹 UI 실행 · 자가진단
- `cqt ui` — 로컬 웹 워크스테이션(`http://127.0.0.1:8765`) 기동 및 브라우저 열기 (`--port`, `--no-browser`, `--smoke` 지원)
- `cqt doctor --json` — Python 버전, 저장소/웹 UI 의존성(`web_ui_available`, `web_static_built`), `live_trading_enabled: false` 진단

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
  ```bash
  cqt benchmark --bars 35040 --timeframe 15m --json
  ```
- `cqt sample-workspace` — 시연 및 검증용 샘플 워크스페이스를 생성합니다.
- `cqt release-manifest` — 패키징된 코드·빌드된 웹 정적 리소스의 SHA-256 릴리즈 매니페스트를 생성/검증합니다.
  ```bash
  cqt release-manifest --json
  ```

---

## 5. 문제 해결 (Troubleshooting)

1. **`cqt ui` 실행 시 웹 정적 빌드 누락 오류가 발생하는 경우**
   - `web/`에서 `npm ci && npm run build`를 실행해 `src/cryptoquanttrading/web/static/index.html`을 생성한 뒤 `cqt doctor --json`의 `web_static_built: true`를 확인하세요.
2. **지정 포트가 이미 사용 중인 경우**
   - `cqt ui --port 8766`처럼 다른 로컬 포트를 지정해 실행하세요.
3. **예전 버전 워크스페이스를 열 때 스키마 불일치가 발생하는 경우**
   - `cqt migrate`를 실행하면 자동 백업(`WorkspaceBackupReport`)을 먼저 생성한 뒤 스키마와 설정을 v1.0.0 기준으로 마이그레이션합니다.
4. **데이터 갭이나 외부 데이터/AI 응답 장애로 모의투자 주문이 중단된 경우**
   - 이는 설계된 안전 동작(`WAIT` 상태 전환 및 `STRICT_OBSERVED` 가드)입니다. `cqt quality` 및 `cqt verify-recovery`로 데이터 무결성과 지갑 복구 상태를 먼저 점검하세요.
