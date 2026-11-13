# ADR-0003: 시점 가용성 모드·스냅샷 원천 근거·가격 정정 불변 정책

- 상태: 승인됨 (Phase 2 감사 패치 `P2-G4`)
- 날짜: 2026-11-13
- 관련 문서: [DATA_CONTRACT.md](../DATA_CONTRACT.md), [0002-local-ingest-and-snapshot.md](./0002-local-ingest-and-snapshot.md)

## 배경

Phase 1–2까지의 구현에서 캔들 데이터에는 `open_time`, `close_time`, `available_at` 및 수집 시점의 `observed_at`(`raw_pages.observed_ms`)이 존재하지만, 백테스트·리서치에서 미래 정보 누수(lookahead)를 막기 위한 가용성 판정 규칙과 스냅샷 원천 증적 조회 방법, 과거 봉의 가격 정정(revision) 처리 기준을 코드·계약·ADR 수준으로 명확히 고정할 필요가 있었다.

## 결정

1. **시간 의미론 (Time Semantics)**
   - `open_time`: 봉의 시작 시각(UTC-aware, 타임프레임 경계 정렬 필수).
   - `close_time`: `open_time + timeframe.duration`으로 계산되는 봉의 종료 시각.
   - `available_at`: 원천이 명시한 가용 시각. 누락된 경우 `close_time`을 이론적 최소 가용 시각으로 본다.
   - `observed_at`: 로컬 수집기가 해당 원시 응답 페이지(`raw_pages`)를 실제로 관측·수신한 시각.

2. **이중 가용성 모드 (`AvailabilityMode`)**
   - `theoretical_reconstruction` (`"theoretical_reconstruction"`): 과거 구간 재구성 시 사용하며, `effective_available_at`은 `candle.known_at`(`available_at or close_time`)을 반환한다(`observed_at`이 전달되면 UTC-aware 검증은 수행하되 이론 가용 시각에는 `known_at`을 유지).
   - `strict_observed` (`"strict_observed"`): 실시간/모의추적 등 실제 관측 지연까지 엄격히 통제할 때 사용하며, `observed_at`이 없거나 `observed_at < candle.close_time`이면 가용하지 않은(`None` / `False`) 것으로 판정하고, 그 외에는 `max(candle.known_at, observed_at)` 이후(`<= as_of`)부터만 가용한 것으로 판정한다.
   - 모든 `as_of`, `observed_at` 비교 입력은 UTC-aware `datetime`이어야 하며, naive `datetime`은 `ValidationError`로 거부한다.

3. **스냅샷 원천 근거 (`raw_pages` ↔ `snapshots`)**
   - `snapshots` 테이블은 `snapshot_id`, `parquet_sha256`, `missing_count`, `allow_gaps`를 저장하고, 스냅샷 Parquet는 시간축(`open_ms`)·가격/수량 Decimal UTF-8·`available_ms`를 불변 고정한다.
   - `SQLiteCatalog.list_raw_pages(market, timeframe, start, end)`로 스냅샷 구간 `[start, end)`와 겹치는 `raw_pages` 메타데이터(`observed_ms`, `relative_path`, `payload_sha256`)를 조회해 스냅샷이 어떤 원시 응답과 관측 시각에서 생성되었는지 추적할 수 있다.

4. **가격 정정 및 불변 충돌 거부 정책 (Immutable Conflict Rejection)**
   - `catalog.sqlite3`의 `candles` 및 `snapshots/*.parquet`는 동일 키(`exchange, kind, symbol, timeframe, open_ms`)에 대해 동일 값 재적재(idempotent upsert)만 허용한다.
   - 동일 `open_ms`에 대해 OHLCV 또는 `available_ms` 값이 기존과 충돌하면 조용히 덮어쓰지 않고 `DataIntegrityError`로 즉시 거부한다.
   - 거래소 과거 봉 정정이나 스냅샷 수정이 필요한 경우에는 기존 스냅샷을 변조하지 않고 별도 원시 적재 및 신규 `snapshot_id` 생성 절차를 통해서만 다룬다.

5. **미래 봉·미완성 봉 필터링**
   - 거래소 어댑터(`BybitKlineSource`)는 `open_time >= window_end`인 미래 구간 봉과 `close_time > observed_at`인 미종료 봉을 적재 대상에서 제외한다.

## 결과

- `cryptoquanttrading.domain`에 `AvailabilityMode`, `effective_available_at`, `is_candle_available`이 추가되었고 `cryptoquanttrading.data.quality`에 `filter_available_candles`가 제공된다.
- `SQLiteCatalog`의 시간 변환이 부동소수점 반올림 오차 없는 정확한 정수 밀리초 연산으로 통일되었고 `list_raw_pages`가 추가되었다.
- `schema_meta.version = 1` 및 Parquet 스키마는 변경 없이 유지된다.
