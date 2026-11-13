# 기존 GitHub 저장소에 Phase 1–2 ZIP 적용하기

**대상:** `https://github.com/lemon0192/CryptoQuantTrading`

ZIP을 GitHub에 올리는 것만으로 파일이 적용되지는 않습니다. ZIP을 **압축 해제**하고 **기존 저장소의 파일을 덮어쓴 뒤 git commit/push** 해야 합니다. `.git` 폴더는 절대 삭제/복사하지 마세요.

## 권장: Windows PowerShell + Git

아래 예시는 ZIP을 Downloads에 내려받았고, 작업 폴더를 Desktop에 만들 때입니다. 파일명에 맞게 조정하세요.

```powershell
cd "$env:USERPROFILE\Desktop"
git clone https://github.com/lemon0192/CryptoQuantTrading.git
Expand-Archive "$env:USERPROFILE\Downloads\CryptoQuantTrading_Phase1_2_v0.2.0.zip" -DestinationPath ".\cqt_patch" -Force

# 압축파일 내부의 CryptoQuantTrading\...을 기존 Git 저장소에 복사
robocopy ".\cqt_patch\CryptoQuantTrading" ".\CryptoQuantTrading" /E /XD .git .venv __pycache__ .pytest_cache

cd ".\CryptoQuantTrading"
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .

git status
git add .
git commit -m "Implement phases 1-2 Bybit ingestion and Parquet snapshots"
git push origin main
```

> `robocopy`는 복사가 성공해도 특수한 종료코드(1~7)를 줄 수 있습니다. PowerShell에서 다음 명령이 계속 실행되는지와 복사 결과를 확인하세요. 파이썬 3.13만 있으면 `py -3.13`으로 바꾸세요.
>
> 기존에 저장소를 로컬에 복제해둔 경우에는 `git clone` 대신 해당 폴더에서 `git pull`한 뒤 `robocopy`를 진행하세요.

## 더 안전한 방법: 새 브랜치와 PR

`git add .` 전에 아래 명령으로 독립 브랜치를 만들 수 있습니다.

```powershell
git checkout -b feature/phase1-2-data-pipeline
git add .
git commit -m "Implement phases 1-2 Bybit ingestion and Parquet snapshots"
git push -u origin feature/phase1-2-data-pipeline
```

이후 GitHub에서 Pull Request를 만들고 **Actions CI 결과를 확인한 후** 병합하세요. 개인 프로젝트라도 이 방식이 되돌리기에 유리합니다.

## GitHub 웹 UI로 수동 업로드

작업량이 많아 파일/폴더가 모두 온전히 보존되는지 확인하기 어렵습니다. 웹 업로드를 쓰더라도 **ZIP 그대로 올리지 말고 압축 해제 후 프로젝트 안의 파일들을 업로드**하세요. `src/`, `tests/`, `docs/`, `.github/`, `pyproject.toml`을 누락하면 실행이 실패합니다. 때문에 이 경우도 Git 기반 적용을 권장합니다.
