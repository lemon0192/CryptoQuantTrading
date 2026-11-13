# ROADMAP — 구현 상태 (Phase 0–2 구현 / 통합 환경 확인 대기)

| Phase | 범위 | Exit Gate |
|---|---|---|
| **0 (done)** | 패키지, 설정, 로그, 오류, 도메인 계약, 테스트, CI, 설계 문서 | 새 환경 설치, CLI, 자동 테스트 통과 |
| **1 (implemented)** | Bybit 현물 OHLCV, 기간 분할 수집, 이어받기, API 제한 대응 | 같은 요청 반복 시 중복 없이 복구 |
| **2 (implemented; integration pending)** | Raw/Normalized/Snapshot, Parquet/DuckDB/SQLite, 품질 검증 | 동일 스냅샷 재조회·해시 확인 |
| 3 | SMA/RSI/돌파 지표, Buy&Hold 및 순수 전략 함수 | 미래 데이터 누수 테스트 통과 |
| 4 | 다음 봉 체결, 수수료, 슬리피지, 현금·포지션 원장 | 수작업 거래 계산과 일치 |
| 5 | 수익률, MDD, Sharpe, 거래 통계 및 비용 분석 | 독립 검산값과 일치 |
| 6 | 실험 기록, 비교, Grid Search, Walk-Forward | 동일 입력 결과 재현 |
| 7 | PySide6/QML UI, 워커/취소/에러 상태 | UI 종료·취소 중 데이터 손상 없음 |
| 8 | 회귀/부하/배포 검수, Windows 패키지 | 깨끗한 환경에서 설치·재현 |

**MVP에서는 실주문을 제출하지 않는다.**

후속 버전: v0.2 파생/선물 연구 → v0.3 거시경제/통화량 → v0.4 뉴스 이벤트 연구 → v0.5 온체인/ML 연구 → v0.6 모의매매 → v1.0 통제된 실거래.

Phase 1–2 코드는 개발·테스트 픽스처 검증을 마쳤으나 본 작성 환경에 pyarrow/duckdb가 없어서 Parquet/DuckDB 실통합과 온라인 Bybit 호출은 미검증이다. GitHub Actions 후 통합 게이트를 닫는다.
