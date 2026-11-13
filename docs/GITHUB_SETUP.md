# GitHub 저장소 게시 방법

이 프로젝트의 배포용 ZIP은 GitHub 원격 저장소를 아직 만들지 않았을 때도 로컬에서 실행할 수 있습니다.

## 1. Private 저장소 생성

1. https://github.com/new 접속
2. Owner: 본인의 계정 선택
3. Repository name: `CryptoQuantTrading`
4. Visibility: **Private** 권장 (상용 프로젝트 지식재산 보호 목적)
5. ChatGPT GitHub 커넥터로 바로 코드를 올리고 싶다면 **Add a README file**을 체크한 후 저장소를 생성하고 URL을 공유합니다. (연결된 GitHub 커넥터에는 새 저장소 생성 권한이 없을 수 있습니다.)

## 2. 로컬 ZIP에서 직접 업로드하려면

GitHub에 빈 저장소(README 자동 추가 없이)를 만든 경우, ZIP을 압축 해제한 폴더에서 PowerShell을 실행합니다.

```powershell
cd CryptoQuantTrading
git init -b main
git add .
git commit -m "chore: bootstrap CryptoQuantTrading Phase 0"
git remote add origin https://github.com/<YOUR_USERNAME>/CryptoQuantTrading.git
git push -u origin main
```

`<YOUR_USERNAME>`을 실제 계정명으로 바꿔야 합니다. Git을 처음 쓰는 경우 GitHub 인증 및 `git config user.name` / `git config user.email` 설정이 필요할 수 있습니다. ZIP 안의 `.gitignore`는 `.env`, 로컬 DB, Parquet, 로그 등을 제외합니다.

## 3. README가 있는 저장소에 수동 업로드하려면

먼저 해당 저장소를 `git clone`하고, ZIP의 파일들을 클론 폴더 안에 복사해 커밋 및 푸시합니다. 초기 이력을 덮어쓰기 위해 `--force`를 사용하지 마세요.

## 4. 게시 후 확인

GitHub 저장소 Actions 화면에서 `Phase 0 checks`가 성공하는지 확인합니다. 네 환경에서 아래 명령도 실행하세요.

```powershell
python -m pip install -e ".[dev]"
python -m pytest -q
python -m cryptoquanttrading doctor --json
```

Phase 0에는 실제 거래나 거래소 인증이 필요하지 않습니다. API 키 및 비밀값을 README, Issue, 소스코드 또는 커밋에 기입하지 마세요.
