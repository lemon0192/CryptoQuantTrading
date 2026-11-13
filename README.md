# CryptoQuantTrading

**로컬 우선 암호화폐 퀀트 리서치 플랫폼** — Phase 0: 프로젝트 기반 구축.

> 현재 버전은 거래소 연결, 매매 신호, 백테스트, UI 또는 자동매매 기능을 제공하지 않습니다.
> 실거래 API 키가 필요하지 않으며 주문을 제출하지 않습니다.

## 목표

1. 신뢰할 수 있는 데이터 수집 및 Point-in-Time 데이터 보존
2. 전략과 체결 시뮬레이터의 엄격한 분리
3. 수수료·슬리피지·MDD를 반영한 재현 가능한 백테스트
4. 실험 기록, Walk-Forward 검증, 전략 간 공정한 비교
5. Phase 0~8을 거쳐 Windows 데스크톱 UI(PySide6/QML)로 확장

## 빠른 시작 (PowerShell, Python 3.12+)

```powershell
cd CryptoQuantTrading
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
cqt version
cqt doctor --json
cqt init
python -m pytest -q
```

이미 사용 가능한 Python 3.13을 쓰는 경우 `py -3.13`을 사용해도 됩니다. 이 프로젝트는 3.12/3.13을 CI에서 테스트하도록 구성합니다. Windows PowerShell에서 스크립트 실행 정책으로 활성화가 막히면 `.venv\Scripts\python.exe -m pip install -e ".[dev]"`처럼 가상환경의 Python을 직접 호출할 수 있습니다.

설치된 콘솔 명령 대신 다음 명령도 가능합니다.

```powershell
python -m cryptoquanttrading doctor --json
python -m cryptoquanttrading init
```

- `doctor`: 설정을 읽고 환경을 출력합니다. 폴더/파일을 생성하지 않습니다.
- `init`: 설정된 데이터 및 로그 폴더를 생성하고 회전 로그를 초기화합니다.
- `version`: 현재 버전을 출력합니다.

설정은 환경 변수로 변경할 수 있습니다. `CQT_DATA_DIR`, `CQT_LOG_DIR`, `CQT_LOG_LEVEL`, `CQT_JSON_LOGS`는 [`.env.example`](.env.example)에 예시가 있습니다. `.env`는 자동 로드되지 않습니다. 필요한 변수는 셸 환경에 지정하세요.

## 구조

```text
src/cryptoquanttrading/
  cli.py              # Phase 0 CLI: doctor / init / version
  config.py           # 환경변수 → 불변 설정
  logging_config.py   # UTC JSON 로그 / 회전 파일 로그
  errors.py           # 안정적인 오류 코드
  domain/
    models.py         # Exchange, MarketKind, Market, Timeframe, Candle
    contracts.py      # 데이터/저장소/전략 Protocol

docs/
  ARCHITECTURE.md     # 구조 및 의존성 정책
  DATA_CONTRACT.md    # 데이터 시간 규칙 / 정합성
  BACKTEST_SPEC.md    # 이후 시뮬레이터 명세
  ROADMAP.md          # 구현 단계 및 종료 조건
  PHASE0_ACCEPTANCE.md

tests/                # 단위·CLI 검증
.github/workflows/ci.yml
```

## 원칙

- 모든 내부 시간은 timezone-aware UTC. 캔들은 `[open_time, close_time)`의 반열린 구간입니다.
- 캔들의 종가는 종료 시점 이전에 알 수 없습니다. 지표/전략은 `known_at` 이후에만 활용합니다.
- 가격/거래량은 부동소수점이 아니라 `Decimal`로 표현합니다.
- 원시 데이터, 정규화 데이터, 실험 스냅샷을 별개로 관리합니다(Phase 1~2 구현 예정).
- 사용자 비밀키나 인증 헤더를 출력·기록하지 않습니다.
- 개발 초기에는 실제 주문·지갑·증거금 기능을 구현하지 않습니다.

## 라이선스/공개

프로젝트의 사용·배포 라이선스는 별도로 결정하기 전까지 **공개 오픈소스 라이선스를 부여하지 않습니다**. 새로운 GitHub 저장소는 우선 **Private**로 생성하는 것을 권장합니다.

## 다음 단계

[ROADMAP](docs/ROADMAP.md)에 따라 Phase 1에서 Bybit 공개 OHLCV API 어댑터와 이어받기 수집 기능을 구현합니다. Phase 0 문서·인터페이스를 수정할 때는 ADR(설계 결정 기록)을 추가하세요.
