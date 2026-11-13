# CryptoQuantTrading

**로컬 우선 암호화폐 퀀트 리서치 플랫폼 — Phases 0–2 · v0.2.0**

현재 구현한 것은 **Bybit 현물 OHLCV 데이터 수집 → 중복 방지·이어받기 → 데이터 품질 검사 → 불변 Parquet 스냅샷 및 DuckDB 읽기**까지입니다. 거래 실행, 전략, 백테스트, UI, API 키는 이 버전에 없습니다. 실거래 주문을 보내는 코드는 포함하지 않습니다.

> 주의: 이 ZIP은 GitHub의 기존 저장소 파일을 바꾸는 **전체 프로젝트 소스 스냅샷**입니다. GitHub 웹에서 ZIP을 그대로 업로드하면 자동으로 압축이 풀리지 않습니다. [GitHub 업로드 안내](docs/GITHUB_UPLOAD.md)를 먼저 읽으세요.

## 1. 설치 (Windows PowerShell)

Python 3.12 또는 3.13을 사용하세요. 아래는 Python 3.12 예시입니다. 3.13만 설치된 환경이면 `py -3.12`를 `py -3.13`으로 바꿉니다.

```powershell
cd CryptoQuantTrading
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m cryptoquanttrading doctor --json
.\.venv\Scripts\python.exe -m pytest -q
```

`pyarrow`와 `duckdb`는 `pip install -e ".[dev]"` 명령에 포함돼 설치됩니다. 본 프로젝트의 자동 테스트는 GitHub Actions에서 Windows/Linux × Python 3.12/3.13 조합으로 실행하도록 설정했습니다. 

## 2. 사용 예시

모든 시각은 UTC입니다. 시작 시각은 **포함**, 종료 시각은 **제외**합니다. 날짜만 입력한 `2026-11-01`은 UTC 자정입니다. 예시 날짜는 과거 데이터 수집 연습용이며 어떤 실거래를 수행하지 않습니다.

```powershell
# 작업 폴더 및 로그 초기화
.\.venv\Scripts\python.exe -m cryptoquanttrading init

# BTCUSDT 1시간 봉 2일치 수집 (Bybit spot 공개 API)
.\.venv\Scripts\python.exe -m cryptoquanttrading collect --symbol BTCUSDT --timeframe 1h --start 2026-11-01 --end 2026-11-03 --json

# 동일 요청을 다시 실행하면 이미 완성된 구간은 재사용
.\.venv\Scripts\python.exe -m cryptoquanttrading collect --symbol BTCUSDT --timeframe 1h --start 2026-11-01 --end 2026-11-03 --json

# 저장된 데이터의 품질 검사 (누락이 있으면 종료코드 3)
.\.venv\Scripts\python.exe -m cryptoquanttrading quality --symbol BTCUSDT --timeframe 1h --start 2026-11-01 --end 2026-11-03 --json

# 불변 스냅샷 목록 조회
.\.venv\Scripts\python.exe -m cryptoquanttrading snapshots --json

# 위 출력에서 확인한 snapshot ID로 DuckDB/Parquet 조회
.\.venv\Scripts\python.exe -m cryptoquanttrading query-snapshot snap_여기에ID --limit 10 --json
```

빠진 캔들이 있으면 기본 `collect` 명령은 스냅샷 생성을 **거부**하지만, 이미 받은 캔들은 SQLite에 남습니다. 먼저 `quality`로 빠진 구간을 살펴보세요. 불완전한 데이터를 분석용으로 꼭 보존하려면 다음처럼 명시적으로 허용할 수 있습니다.

```powershell
# 누락을 기록하면서 불완전한 스냅샷 생성: 주의해서 사용
.\.venv\Scripts\python.exe -m cryptoquanttrading collect --symbol BTCUSDT --timeframe 1h --start 2026-11-01 --end 2026-11-03 --allow-gaps --json

# Parquet 없이 SQLite에 수집만 저장 (예: 수집 디버깅)
.\.venv\Scripts\python.exe -m cryptoquanttrading collect --symbol ETHUSDT --timeframe 4h --start 2026-11-01 --end 2026-11-05 --no-snapshot --json
```

## 3. 현재 기능

| 기능 | 내용 |
|---|---|
| Bybit V5 현물 시세 | 공개 REST `/v5/market/kline` (API 키 불필요), BTCUSDT/ETHUSDT 이외 정규화된 심볼도 지원 |
| 기간 분할 | 1~1,000봉 단위로 UTC 경계 분할, API 최신순 응답을 과거→현재 정렬 |
| 실패 대응 | HTTP 429/5xx, 네트워크 실패, Bybit 일부 재시도 코드에 제한적 재시도 |
| 이어받기 | 정상 저장된 데이터가 완비된 시간 구간은 API 재호출 건너뜀; 불완전 구간은 재요청 |
| 원본 수집 | 요청 URL, 타임스탬프, 응답 JSON을 SHA256 이름으로 기록 |
| 정규화 저장 | SQLite `candles` 테이블에 UTC 밀리초 + Decimal 문자열 보존 |
| 품질 검사 | 중복, 충돌, 가격 범위, 완성 봉, UTC 정렬, 누락 구간 확인 |
| 스냅샷 | 결정적 내용 ID, 불변 Parquet, 파일 SHA256, SQLite 스냅샷 인덱스 |
| 조회 | DuckDB `read_parquet`로 검증된 스냅샷만 읽음 |

`collect`은 현재 시각 이후 및 아직 확정되지 않은 봉을 수집하지 않습니다. 데이터가 늦게 반영되거나 역사적으로 수정되는 경우 자동으로 모든 기존 봉을 다시 다운로드하지는 않습니다. 수동 재검증·수정 데이터 버전 관리 정책은 별도 단계로 다룹니다.

**제한 사항:** Bybit 현물과 지원 타임프레임(`1m`, `5m`, `15m`, `1h`, `4h`, `1d`)만 실제 수집 지원. Binance와 선물 마켓은 아직 미구현. 누락 봉은 합성/보간하지 않습니다. 저장된 캔들 값과 상충하는 새 값은 자동 덮어쓰지 않고 오류로 보고합니다. 단일 실행 프로세스(단일 작성자) 가정입니다.

## 4. 저장 구조

기본 작업 폴더는 Windows `%LOCALAPPDATA%\CryptoQuantTrading`입니다. 환경변수 `CQT_DATA_DIR`, `CQT_LOG_DIR`로 변경할 수 있습니다.

```text
<DATA_DIR>/
  catalog.sqlite3               # 캔들 스테이징 + 원본/스냅샷 인덱스
  raw/bybit/<sha256>.json        # API 원본 수신 기록 (공개 API 응답)
  snapshots/snap_<id>.parquet   # 불변 분석용 데이터
  logs/cqt.log                  # 앱 로그
```

Parquet의 가격과 거래량은 정밀도 유지를 위해 문자열로 저장합니다. DuckDB SQL 분석에서는 필요에 따라 `DECIMAL`로 명시적 캐스팅하세요. 중요한 계산에서 부동소수점 변환에 주의하세요.

## 5. 프로젝트 구조

```text
src/cryptoquanttrading/
  adapters/exchanges/bybit.py  # Public Bybit V5 OHLCV, bounded retry
  data/quality.py              # 범위·누락·중복 및 자료 검증
  data/ingest.py               # 시간 창 단위 이어받기 수집
  storage/catalog.py           # SQLite 원본/정규화/스냅샷 인덱스
  storage/snapshots.py         # PyArrow Parquet + DuckDB read-only query
  domain/                     # Phase 0 시장/캔들 계약
  cli.py                      # collect / quality / snapshots / query-snapshot 등

tests/                        # 네트워크 없는 테스트 픽스처
.github/workflows/ci.yml      # 4개 OS/Python 매트릭스 조합

docs/                        # 아키텍처·데이터 계약·로드맵·업로드 가이드
```

## 6. 테스트 상태와 제약

이 릴리스의 작성 환경에서는 외부 패키지 서버 접근이 차단되어 `duckdb`, `pyarrow`, `ruff`를 새로 설치할 수 없었습니다. **로컬 검증은 75개 통과, 1개 테스트 모듈(스냅샷 통합 3개 테스트) 건너뜀** 상태입니다. 온라인 Bybit 실제 호출도 실행하지 않았습니다. GitHub Actions에서는 `CQT_REQUIRE_STORAGE_DEPS=1`을 설정해 의존성 누락 시 테스트가 생략되지 않고 실패하도록 했습니다.

따라서 **Parquet/DuckDB 실제 통합, Windows 설치, Bybit 운영망 API는 아직 검증이 필요**합니다. 압축파일은 구현된 소스이지만, 이 항목까지 완전 검증한 제품 릴리스는 아닙니다.

자세한 검수 표: [Phase 1–2 Acceptance](docs/PHASE1_2_ACCEPTANCE.md).

## 7. 다음 단계

Phase 3: 지표(SMA/RSI/Donchian), 순수 전략 인터페이스, 신호의 미래 정보 참조 방지. Phase 4 이후 백테스트 시뮬레이터를 구현합니다. [ROADMAP](docs/ROADMAP.md) 참고.

## 보안 및 라이선스

API 비밀키는 필요 없으며, 실거래 API 엔드포인트를 호출하지 않습니다. 라이선스가 확정될 때까지 모든 저작권은 보유되며 명시적인 오픈소스 라이선스는 부여하지 않았습니다. 저장소는 우선 Private를 권장합니다.
