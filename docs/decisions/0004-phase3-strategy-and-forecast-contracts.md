# ADR-0004: Phase 3 순수 지표·전략·예측 계약 격리 설계

- 상태: 승인됨 (Phase 3 `v0.3.0`)
- 날짜: 2026-11-13
- 관련 문서: [ARCHITECTURE.md](../ARCHITECTURE.md), [DATA_CONTRACT.md](../DATA_CONTRACT.md), [0003-time-semantics-and-availability-modes.md](./0003-time-semantics-and-availability-modes.md)

## 배경

Phase 3에서는 기술적 지표, 규칙 기반 현물 Long/Flat 전략, 스냅샷 기반 신호 CLI, 그리고 AI/연구용 예측·시나리오·근거·의사결정 스키마를 도입한다. 이 계층이 데이터베이스·네트워크·GUI·주문 코드에 의존하거나 숨은 가변 상태를 보관하면 백테스트·리플레이에서 미래 데이터 누수(lookahead) 및 재현성 훼손 위험이 커진다.

## 결정

1. **코어 격리 (`cryptoquanttrading.core`)**
   - `core/indicators`, `core/strategies`, `core/forecasts` 패키지는 도메인 계약과 표준 라이브러리(`decimal`, `datetime`, `hashlib`, `json` 등)만 사용한다.
   - `sqlite3`, `duckdb`, `pyarrow`, HTTP/소켓, GUI, `adapters`, `storage` 모듈을 import하지 않으며 이를 AST 정적 검사 테스트(`tests/test_strategy_contracts.py`)로 강제한다.

2. **시점 불변 `Observation` 및 순수 전략 함수**
   - `Observation` 생성자는 `candles`가 `open_time` 오름차순이며 `is_candle_available(..., as_of, mode=...)`를 만족하는지 검증해 미래/미관측 봉 유입을 차단한다.
   - `DonchianBreakoutStrategy`와 `RsiMeanReversionStrategy`처럼 히스테리시스(직전 포지션 유지)가 필요한 전략도 객체 내부 가변 필드에 상태를 누적하지 않고 `Observation.candles`의 과거 시계열을 순수하게 재평가해 `t` 시점 신호가 `t+1` 이후 봉 변경에 불변이 되도록 한다.
   - `StrategyConfig.parameters`는 `float`를 금지하고 `str | int | bool | Decimal` 불변 매핑으로 고정해 플랫폼 간 해시(`config_hash`) 재현성을 보장한다.

3. **지표 결측·워밍업 정직성**
   - SMA, Wilder RSI, Donchian Channel은 `Decimal` 산술로 계산하고 워밍업 부족 시 `0`으로 위장하지 않고 `None`과 `IndicatorStatus.reason`을 반환한다.
   - 연속 봉 간격 갭은 기본 `GapPolicy.REJECT`에서 `DataIntegrityError`로 거부하며, `GapPolicy.ALLOW_GAPS` 선택 시 `gap_count`로 누락 사실을 기록한다.

4. **예측과 실행의 분리 (`Forecast` / `Decision` / `ActionPlan`)**
   - `Forecast`는 `horizon`, 상호 배타 확률 합계 `1`, 반증(`invalidation`), `model_version`, `risk_policy_version`, 미래 근거 차단을 강제한다.
   - 미확인 소문(`unverified_public_rumor`)이나 `available_at=None` 근거는 감사 기록용으로 보존하되 `strict_replay_evidence()`에서 제외한다.
   - `ActionPlan`은 `simulation_only=True`를 불변식으로 강제해 예측·결정 스키마가 거래소 실주문으로 직결되지 않도록 차단한다.

## 결과

- 저장소·CLI·향후 Phase 4 백테스트/Phase 7 리플레이 코어가 동일한 `PureStrategy`·`Signal`·`Forecast` 계약을 재사용할 수 있다.
- Phase 3 범위에서는 여전히 `live_trading_enabled: false` 및 비실주문 정책을 유지한다.
