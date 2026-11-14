# LLM API 키 등록 및 설정 가이드 (리서치 전용)

이 문서는 **CryptoQuantTrading (Phase 10 · 매크로 인텔리전스 콕핏)**에서 AI 리서치 기능을 사용하기 위해 LLM API 키를 등록하는 방법을 안내합니다.

> **중요 보안 원칙:** 이 앱의 API 키 설정(`LLMConfigStore`)은 실거래 주문용 거래소 키가 아닌 **리서치 전용**입니다. 설정 메타데이터(`llm_provider_config.json`)에는 평문 API 키를 저장하지 않으며, UI에서 입력한 키는 Windows DPAPI 보호 저장소(`.llm_secret.dpapi`, 현재 사용자/PC 바인딩 암호화)로 분리 보관됩니다. 과거 버전에서 평문 `llm_secret`가 포함된 설정 파일을 불러올 경우 자동으로 보호 저장소로 이관(migration)하고 JSON 파일의 평문 키는 즉시 삭제합니다.

---

## 1. 프로그램(GUI) 실행 방법

Windows PowerShell에서 프로젝트 루트(`f:\QuantTrading`)로 이동한 뒤 아래 명령어를 실행합니다.

```powershell
.\.venv\Scripts\python.exe -m cryptoquanttrading ui
```

- UI 패키지가 없는 환경이라면 먼저 `.\.venv\Scripts\python.exe -m pip install -e ".[ui]"`로 PySide6를 설치하세요.
- 정상 실행 여부를 빠르게 확인하려면 `.\.venv\Scripts\python.exe -m cryptoquanttrading ui --smoke`를 실행할 수 있습니다.

---

## 2. GUI에서 API 키 등록하기 (권장)

1. 앱 상단 또는 **매크로 콕핏(Macro Cockpit)** 화면에서 **AI 설정** 버튼을 클릭합니다.
2. 설정 창이 열리면 아래 4가지 항목을 입력한 뒤 **저장 및 적용**을 누릅니다.
   - **AI 제공자**: `Google Gemini API` (`gemini`), `OpenAI API` (`openai`), `Ollama (로컬)` (`ollama`), `폴백` (`fallback`) 중 선택
   - **모델 이름**: 사용할 모델 ID 입력
   - **API 엔드포인트**: 호출할 API URL 입력
   - **LLM API 키**: 발급받은 API 키 입력 (비밀번호 형태로 마스킹 처리됨)

### 저장 위치
설정을 저장하면 아래 경로에 메타데이터와 보호된 시크릿이 분리 보관됩니다.
- 기본 경로(Windows):
  - 설정 메타데이터(비비밀): `%LOCALAPPDATA%\CryptoQuantTrading\llm_provider_config.json`
  - 암호화된 API 키(Windows DPAPI): `%LOCALAPPDATA%\CryptoQuantTrading\.llm_secret.dpapi`
- 사용자 지정 경로: 환경 변수 `CQT_DATA_DIR`이 설정된 경우 `<CQT_DATA_DIR>\llm_provider_config.json` 및 `.llm_secret.dpapi`

> 키 입력란을 비워두고 저장하면 기존 보호 저장소의 키가 유지되며, UI 입력란을 비운 채 삭제/해제하려면 아래 4번의 환경 변수 방식을 사용하는 것이 권장됩니다.

---

## 3. 제공자별 추천 입력값

### A. FactChat (부천대학교 생성형 AI 활용 플랫폼 API Gateway) 사용 시
본 프로그램의 `openai` 어댑터는 `API 엔드포인트` 입력값을 **전체 요청 URL 그대로** `POST` 호출하고 `Authorization: Bearer <API_KEY>` 헤더를 전송합니다. 따라서 FactChat 게이트웨이 키를 사용할 때는 아래와 같이 **OpenAI API** 모드로 설정하세요.

| 항목 | 입력값 |
|---|---|
| **AI 제공자** | `OpenAI API` (`openai`) |
| **모델 이름** | 게이트웨이에서 지원하는 모델명 (예: `gpt-4.1-mini`, `gemini-2.5-flash` 등) |
| **API 엔드포인트** | `https://api.baze.co/v1/gateway/chat/completions/` |
| **LLM API 키** | 발급받은 FactChat API Gateway 키 |

> **주의:** 엔드포인트에 기본 주소(`https://api.baze.co/v1/gateway`)만 입력하면 뒤에 `/chat/completions/`가 자동으로 붙지 않아 호출이 실패할 수 있습니다. 반드시 `/chat/completions/`까지 포함해 입력하세요.
> 또한 `Google Gemini API` 모드는 `x-goog-api-key` 헤더를 사용하므로, `Authorization: Bearer`를 지원하는 FactChat 게이트웨이에서는 `OpenAI API` 모드로 연결하는 것이 안전합니다.

### B. 공식 OpenAI / Google Gemini / 로컬 Ollama 직접 사용 시

| AI 제공자 | 기본 모델 이름 | 기본 API 엔드포인트 |
|---|---|---|
| `Google Gemini API` (`gemini`) | `gemini-2.5-flash` | `https://generativelanguage.googleapis.com/v1beta` |
| `OpenAI API` (`openai`) | `gpt-4.1-mini` | `https://api.openai.com/v1/chat/completions` |
| `Ollama` (`ollama`) | `qwen2.5:7b-instruct` | `http://127.0.0.1:11434/api/generate` (API 키 불필요) |
| `Fallback` (`fallback`) | `macro-weighted-v1` | (외부 호출 없이 내장 규칙 기반 폴백 동작) |

---

## 4. 환경 변수로 등록하기 (최우선 권장)

디스크에 키를 남기지 않고 OS/터미널 환경 변수로 주입할 수 있습니다. **OS 환경 변수가 설정되어 있으면 로컬 저장소 값보다 항상 우선 적용됩니다.**

```powershell
# 모든 제공자 공통 최우선 오버라이드 (선택)
$env:CQT_LLM_API_KEY = "발급받은_API_키"

# OpenAI 호환 (FactChat 포함) 사용 시
$env:OPENAI_API_KEY = "발급받은_API_키"

# Google Gemini 직접 사용 시
$env:GEMINI_API_KEY = "발급받은_API_키"
```

- 우선순위: `CQT_LLM_API_KEY` → 제공자별 환경 변수(`OPENAI_API_KEY` / `GEMINI_API_KEY`) → DPAPI 보호 저장소(`.llm_secret.dpapi`).

---

## 5. 정상 등록 확인 및 문제 해결

- **등록 확인:** AI 설정 창을 다시 열었을 때 입력란 힌트에 `저장됨: sk-a...xyz`처럼 마스킹된 키가 표시되면 정상 저장된 것입니다.
- **키 미설정 시 동작:** API 키가 없더라도 프로그램이 멈추지 않고, `"API 키 미설정 — 매크로 가중치 폴백 사용 중"` 안내와 함께 안전하게 내장 폴백 모드로 동작합니다.
- **HTTP 오류 발생 시:** 엔드포인트 URL 끝에 오타나 경로 누락이 없는지 확인하세요(특히 FactChat은 `/v1/gateway/chat/completions/` 전체 경로 필요).
