# ARCHITECTURE — CryptoQuantTrading v0.1 설계 기준

## 1. 목표 및 경계

**모듈형 모놀리스** + **Ports/Adapters** 패턴. 로컬 연구 워크플로를 우선하고, 이후 분석 워커와 QML UI는 독립 프로세스로 분리할 수 있게 설계한다.

Phase 0: 실행 가능 패키지, CLI, 구성 관리, 로깅, 오류 체계, 불변 시장 데이터 계약, 기본 Protocol, 테스트, CI.

Phase 1–2: Bybit 공개 현물 OHLCV 수집과 제한적 재시도, 페이지 단위 이어받기, SQLite 정규화 스테이징, Raw JSON 아카이브, 데이터 품질 검증, 불변 Parquet 스냅샷 및 DuckDB 조회.

현 버전 제외: 백테스트 실행, 주문, GUI, API 자격증명, 선물/파생 데이터, 뉴스·거시경제.

## 2. 예정 모듈과 책임

| 모듈 | 책임 | 비책임 |
|---|---|---|
| `domain` | Market/Candle/Timeframe 및 프로토콜 | API 호출, DB 드라이버 |
| `config` | 환경 설정 검증, 기본 경로 | 암호/로그 업로드 |
| `logging_config` | 구조화 로그, 로테이션 | 전략 성과 계산 |
| `adapters/exchanges` (P1 완료) | 거래소별 OHLCV 수집/정규화 | 전략 결정 |
| `storage` (P2 구현) | 원시 데이터, 스냅샷, 메타데이터 | 매매 신호 |
| `core/indicators` (P3) | 과거로만 계산 가능한 지표 | HTTP/주문 |
| `core/strategies` (P3) | 목표 포지션 신호 | 실제 체결 |
| `core/backtest` (P4) | 시간 순 이벤트, 원장, 비용 | 시세 수집 |
| `core/analytics` (P5) | 성과/리스크 계산 | 체결 처리 |
| `core/research` (P6) | 비교/최적화/검증 | 실제 주문 |
| `app/ui` (P7) | 사용자의 작업 흐름과 표현 | 백테스트 핵심 계산 |

의존 방향: `UI -> Application Services -> Domain Ports <- Adapters`.

Domain에는 네트워크/GUI/데이터베이스 패키지를 import하지 않는다. 테스트 가능한 순수 계산을 우선한다. 외부 데이터 소스 실패가 UI 또는 시뮬레이터까지 전파되지 않도록 예외 변환과 작업 경계를 둔다.

## 3. 실행 및 프로세스

현재 CLI는 `cqt doctor`, `cqt init`, `cqt version`, `cqt collect`, `cqt quality`, `cqt snapshots`, `cqt query-snapshot`을 지원한다. GUI는 P7에서 추가하며 P4부터 무거운 연산은 별도 워커에서 수행할 수 있도록 실행/결과 직렬화 계약을 유지한다. CLI와 GUI는 동일한 Application Service를 호출해야 한다.

## 4. 코드·테스트 정책

- Python `>=3.12`, 3.12와 3.13 CI 매트릭스.
- 내부 시간 timezone-aware UTC. 저장에는 시간 단위 및 시장 종류 명시.
- 데이터 계약은 immutable dataclass, 포트는 `Protocol` 사용.
- 외부 소스의 가격/수량을 float에 통과시키지 않고 decimal 문자열에서 `Decimal` 변환.
- 네트워크/DB 구현 전에도 최소 단위 테스트를 유지하며, Phase별 Acceptance 기준을 게이트로 사용.
- 비밀키/개인정보/트레이딩 API 토큰을 저장소와 로그에 두지 않는다.

## 5. 계획 변경 기준

실제로 필요한 기능이 생기기 전까지 멀티서비스, 메시지 브로커, 대규모 분산 DB는 도입하지 않는다. 각각의 교체가 필요해지는 시점에 증거와 트레이드오프를 ADR로 기록한다.
