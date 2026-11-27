# CryptoQuantTrading v0.2.0 — Phase 1 + Phase 2

## 포함

- `BybitKlineSource`: 공개 시세 API의 현물 OHLCV, 구간 분할·UTC 정렬·응답 정합성·네트워크 재시도
- `collect`: 전체 데이터를 재다운로드하지 않고 완전한 시간 창을 건너뛰는 재실행 가능한 수집 파이프라인
- `SQLiteCatalog`: 정규화 캔들·원본 페이지 메타데이터 및 스냅샷 인덱스
- `quality`: 결측·중복·충돌·잘못된 봉을 탐지, 완전성 보고서 출력
- `create_snapshot`: 불변 Parquet 저장, 내용 기반 ID, 파일 SHA256 검증, 의도적 결측 허용 플래그
- `query_snapshot`: SHA256 검증 후 DuckDB로 안전하게 읽기
- `cqt collect`, `quality`, `snapshots`, `query-snapshot`
- 공식 API 문서 기반 설정 및 회귀 테스트, Windows/Linux CI 매트릭스

## 호환성

Python 3.12/3.13을 대상으로 작성. PyArrow/DuckDB는 정상 설치 시 기본 의존성으로 포함. Phase 0의 `doctor`, `init`, `version` 및 기본 데이터 모델은 유지.

## 안전성

공개 Bybit GET API만 사용. API 키, 주문, 선물 증거금/청산, 실거래 기능 없음. 가격과 수량을 float로 변환하지 않으며, 데이터 누락은 자동 보간하지 않음.

## 검증 경계

네트워크 및 패키지 설치가 제한된 작성 환경에서는 자동 테스트 75개 통과, Parquet/DuckDB 통합 테스트 모듈 1개(3개 케이스) skip. 실제 Bybit 호출과 Ruff/Windows CI는 업로드 후 확인 필요. 이 버전은 운영 단계의 실거래 소프트웨어가 아님.
