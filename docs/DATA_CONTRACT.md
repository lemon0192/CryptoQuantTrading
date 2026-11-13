# DATA_CONTRACT — 데이터 및 Point-in-Time 규약

## 1. 식별자

`Market(exchange, kind, symbol)`을 최소 시장 식별자로 사용한다. `BTCUSDT`라는 기호만으로는 현물/선물 또는 거래소를 구별할 수 없다.

Phase 0: `Exchange` = `bybit`/`binance`, `MarketKind` = `spot`/`perpetual`. 새로운 거래소 또는 시장은 enum/어댑터 정책 변경을 검토한다.

## 2. 시간과 캔들

- 모든 시각은 **timezone-aware UTC**이며, 임의 로컬 시각을 암묵적으로 UTC라고 간주하지 않는다.
- 캔들 구간은 `[open_time, close_time)`으로 표시한다. `close_time = open_time + timeframe.duration`.
- `open_time`은 UTC 기준 시간 단위 경계에 정렬되어야 한다.
- `available_at`은 확정 봉이 전략에서 실제 이용 가능한 시각이다. 명시하지 않았다면 `close_time`이 이론적 최초 가능 시각이다. 현실 API 지연을 다루는 단계에서는 지연을 반영한다.
- `open/high/low/close`는 유한한 양수 `Decimal`; `volume`은 0 이상 `Decimal`.
- `low <= min(open, close) <= max(open, close) <= high`.
- NaN/Infinity, 역전된 가격 범위, 잘못된 통화시간은 거부한다.

## 3. 과거 데이터의 시각 종류 (P1~P3 구현)

| 필드 | 의미 |
|---|---|
| `event_time` | 사건이나 캔들이 나타내는 시장 시점 |
| `published_at` | 외부에서 공식 발표/게시된 시각 |
| `observed_at` | 수집자가 처음 실제로 감지한 시각 |
| `available_at` | 전략이 정당하게 이용 가능한 시각 |
| `ingested_at` | 로컬 저장소에 기록한 시각 |

발표 시각과 관측 시각을 혼동하지 않는다. 경제지표의 과거 개정값 또는 뉴스 정정값은 별도의 버전으로 기록해야 한다.

## 4. 파이프라인 계약 (P1~P2 예정)

1. Raw 원본 응답 보존(토큰/인증헤더 없음)
2. 타입/시간 단위 확인 및 정규화
3. 중복·누락·이상값 검출
4. Parquet 컬럼 저장 및 SQLite 메타데이터 연동
5. 불변 스냅샷 ID/해시 발급
6. 손상·누락이 있는 경우 명시적 차단 또는 정해진 정책에 따른 제외

데이터가 없다는 이유만으로 합성 가격을 채워 실제 거래가 가능했던 것처럼 만들지 않는다.

## 5. 원본 ↔ 정규화 구분

원본 출처, API 엔드포인트, 요청 범위, 수집 시간, 페이지네이션 결과, 오류/재시도를 기록한다. 정규화는 결정적이며 재실행 가능해야 한다. 시장 시간의 초/밀리초/마이크로초 단위는 명시적으로 파싱한다.

## 6. 전략 인터페이스와의 관계

`Strategy.generate(available_candles)`는 미래 봉을 받으면 안 된다. Phase 3부터 데이터 슬라이싱 책임은 백테스트 실행기가 부담하며, 거래량·가격 등의 지표는 오직 확정되고 이용 가능한 봉에서 계산해야 한다.
