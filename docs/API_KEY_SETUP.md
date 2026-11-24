# LLM API 키 등록 및 설정 가이드 (리서치 전용)

이 문서는 **CryptoQuantTrading (매크로 인텔리전스 콕핏)**에서 AI 리서치 기능을 사용하기 위해 LLM API 키를 등록하는 방법을 안내합니다.

> **중요 보안 원칙:** 이 앱의 API 키 설정(`LLMConfigStore`)은 실거래 주문용 거래소 키가 아닌 **리서치 전용**입니다. 설정 메타데이터(`llm_provider_config.json`)에는 평문 API 키를 저장하지 않으며, UI에서 입력한 키는 보호 저장소(`.llm_secret.dpapi`, Windows DPAPI 암호화)로 분리 보관됩니다. 웹 API 응답에는 절대 평문 키가 내려가지 않으며 `has_key`와 마스킹된 요약(`masked_key`)만 노출됩니다.

---

## 1. 웹 워크스테이션 실행 방법

프로젝트 루트에서 아래 명령어로 로컬 웹 UI(`http://127.0.0.1:8765`)를 실행합니다.

```bash
cqt ui
```

- 처음 실행 전 `web/` 정적 번들이 아직 없다면 `cd web && npm ci && npm run build && cd ..` 후 `pip install -e ".[dev]"`를 실행하세요.
- 정상 실행 여부를 빠르게 확인하려면 `cqt ui --smoke`를 실행할 수 있습니다.

---

## 2. 웹 UI(매크로 콕핏)에서 API 키 등록하기 (권장)

1. 앱 상단 헤더에서 **매크로 콕핏** 버튼을 클릭해 상황실 화면으로 전환합니다.
2. **AI 참모 · 제공자 설정** 패널에서 아래 4가지 항목을 입력한 뒤 **설정 저장**을 누릅니다.
   - **AI 제공자**: `Google Gemini API` (`gemini`), `OpenAI API` (`openai`), `Ollama (로컬)` (`ollama`), `폴백` (`fallback`) 중 선택
   - **모델 이름**: 사용할 모델 ID 입력
   - **API 엔드포인트**: 호출할 API URL 입력
   - **API 키 (저장 전용)**: 발급받은 API 키 입력 (비밀번호 마스킹 입력란이며 저장 후에도 브라우저로 재전송되지 않음)

### 저장 위치
설정을 저장하면 아래 경로에 메타데이터와 보호된 시크릿이 분리 보관됩니다.
- 기본 경로(Windows):
  - 설정 메타데이터(비비밀): `%LOCALAPPDATA%\CryptoQuantTrading\llm_provider_config.json`
  - 암호화된 API 키(Windows DPAPI): `%LOCALAPPDATA%\CryptoQuantTrading\.llm_secret.dpapi`
- 사용자 지정 경로: 환경 변수 `CQT_DATA_DIR`이 설정된 경우 `<CQT_DATA_DIR>/llm_provider_config.json` 및 `.llm_secret.dpapi`

> 키 입력란을 비워두고 저장하면 기존 보호 저장소의 키가 유지되며, 키를 완전히 해제하거나 덮어쓰려면 아래 4번의 환경 변수 방식 또는 재입력을 사용하세요.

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

```bash
# 모든 제공자 공통 최우선 오버라이드 (선택)
export CQT_LLM_API_KEY="발급받은_API_키"

# OpenAI 호환 (FactChat 포함) 사용 시
export OPENAI_API_KEY="발급받은_API_키"

# Google Gemini 직접 사용 시
export GEMINI_API_KEY="발급받은_API_키"
```

- 우선순위: `CQT_LLM_API_KEY` → 제공자별 환경 변수(`OPENAI_API_KEY` / `GEMINI_API_KEY`) → 보호 저장소(`.llm_secret.dpapi`).

---

## 5. 정상 등록 확인 및 문제 해결

- **등록 확인:** 매크로 콕핏 설정 영역에 `sk-a...xyz`처럼 마스킹된 키 요약과 `secret_source`가 표시되면 정상 저장된 것입니다.
- **키 미설정 시 동작:** API 키가 없더라도 프로그램이 멈추지 않고, 내장 매크로 가중치 폴백 모드로 안전하게 동작합니다.
- **HTTP 오류 발생 시:** 엔드포인트 URL 끝에 오타나 경로 누락이 없는지 확인하세요(특히 FactChat은 `/v1/gateway/chat/completions/` 전체 경로 필요).
