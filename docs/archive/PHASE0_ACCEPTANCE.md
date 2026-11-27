# Phase 0 Acceptance — 검수 기준

## 범위

Phase 0에서 **실제 구현된 것**과 이후 버전을 구분한다. API 연결/백테스트/UI는 아직 존재하지 않는다.

## 필수 검수 목록

- [ ] Python 3.12 / 3.13 환경에서 패키지 설치 성공
- [ ] `cqt version` / `cqt doctor --json` 정상 종료
- [ ] `doctor`가 파일 시스템을 수정하지 않음
- [ ] `cqt init`이 로컬 폴더와 로그를 생성, 반복 실행 가능
- [ ] 잘못된 로그 레벨/불리언 설정에서 안정적인 오류 코드 반환
- [ ] Market/Timeframe/Candle의 시간·수치 계약 테스트 통과
- [ ] timezone-naive 값 / 비정상 OHLC / NaN / 미완성 봉 이용 시도 차단
- [ ] pytest 및 빌드 검증
- [ ] CI Linux/Windows Python 3.12·3.13 테스트 통과
- [ ] 저장소는 Private로 시작, `.env`/데이터/토큰 파일 Git 제외
- [ ] 설계/데이터/백테스트 사전 명세 문서와 ADR 포함

## 검수 명령

```sh
python -m pip install -e '.[dev]'
python -m pytest -q
python -m compileall -q src
python -m cryptoquanttrading doctor --json
python -m cryptoquanttrading init --json
```

`ruff check .`는 선택된 개발 의존성이 설치된 경우 실행한다.

## 참고

GitHub Actions가 실제로 성공했는지는 원격 저장소에 업로드한 후 확인한다. 로컬 테스트만 통과했다는 이유로 원격 CI를 통과했다고 표시하지 않는다.
