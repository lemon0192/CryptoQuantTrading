# 크립토 퀀트 연구소 UI/UX 전면 개편 디자인 초안 (말빛 디자인 시스템 기반)

> **문서 상태**: 초안 (Stage 3 구현 전 검토용)
> **작성일**: 2026-11-14
> **참조 가이드라인**:
> - [Malbit Design (`DESIGN.md`)](file:///F:/LLM_APP_SOURCE/docs/DESIGN.md)
> - [말빛 디자인 시스템 (`DESIGN_SYSTEM.md`)](file:///F:/LLM_APP_SOURCE/docs/DESIGN_SYSTEM.md)
> **대상 코드베이스**: `src/cryptoquanttrading/ui/` (QML 8개 뷰 + 10개 컴포넌트 + 뷰모델/브리지)

---

## 1. 핵심 진단: 왜 지금 화면이 어렵고 엉성하게 보이는가?

코어·스토리지·SceneGraph(1·2단계)는 안정화되었지만, 현재 화면([Main.qml](file:///F:/QuantTrading/src/cryptoquanttrading/ui/qml/Main.qml) 및 6개 워크스페이스 QML)에는 다음 5가지 UX/디자인 단절이 있습니다.

1. **스냅샷·결과 간 작업 흐름 단절 (`snap_...` ID 수동 복사 문제)**
   - ① 데이터 카탈로그에서 스냅샷을 만들어도 ② 백테스트([BacktestView.qml](file:///F:/QuantTrading/src/cryptoquanttrading/ui/qml/BacktestView.qml)), ⑤ 블라인드 훈련([BlindReplayView.qml](file:///F:/QuantTrading/src/cryptoquanttrading/ui/qml/BlindReplayView.qml)), ⑥ 모의투자([PaperRiskView.qml](file:///F:/QuantTrading/src/cryptoquanttrading/ui/qml/PaperRiskView.qml))에 **스냅샷 선택 콤보박스**가 없어 사용자가 `snap_...` ID를 직접 입력해야 합니다.
   - 한 탭의 결과(예: 스냅샷 생성 완료, 백테스트 완료)가 다음 탭 실행 버튼과 바로 이어지지 않습니다.
2. **전문 용어·개발자식 문자열 입력 노출**
   - 전략 파라미터를 `"fast_period=5, slow_period=20"`처럼 `key=value` 문자열로 타이핑해야 합니다.
   - `(Strategy)`, `(Timeframe)`, `(Open/High/Low/Close)`, `rule_only/hybrid/ai_advisory`, `alpha-exp`, `fc-ui-001`, `(Simulation Only)` 등 영문/개발자 용어가 그대로 남아 있어 직관적 이해를 방해합니다.
3. **말빛 디자인 시스템(`DESIGN_SYSTEM.md`) 부분 미준수**
   - `design_system.py`에서 `radius_control`이 `12`로 남아 있음(말빛 기준: 담는 영역·입력·콤보박스는 `radiusControl = 16`, 버튼·목록 행은 완전 알약 `30` / `height / 2`, 팝업은 `18`·`24`).
   - 상단 헤더 우측 섬에 8개 컨트롤(테마 3버튼·글꼴 `가-`/`%`/`가+`·모션 스위치·사용 안내)이 한꺼번에 펼쳐져 좁은 창(`1020px`)에서 과밀합니다.
   - 말빛의 **베이지(Beige)** / **핑크(Pink)** 선택 테마가 빠진 채 다크·화이트·고대비 3종만 존재합니다.
4. **본문 공간 대비 크롬(장식·여백·다중 테두리) 비중 과다**
   - 상단 헤더 + 워크스페이스 설명 줄 + 상태 배너 + 카드 다중 패딩이 세로 높이를 많이 차지해 정작 [ChartsView.qml](file:///F:/QuantTrading/src/cryptoquanttrading/ui/qml/ChartsView.qml)의 3단 차트(캔들·자산곡선·낙폭)가 좁게 눌립니다.
   - 왼쪽 목록 / 오른쪽 상세를 나누는 **드래그 가능한 분할 핸들(`WorkspaceSplitHandle`, 4×36px 캡슐)**이 없어 고정 폭 비율에 갇혀 있습니다.
5. **초보자 첫 진입 온보딩 부재**
   - 데이터가 없는 초기 상태에서 안내가 `? 사용 안내` 팝업 안에 숨어 있어, 처음 앱을 켠 사용자가 무엇부터 눌러야 할지 알기 어렵습니다.

---

## 2. 말빛 디자인 원칙 재적용 (파운데이션 · 토큰 · 틀)

[DESIGN.md](file:///F:/LLM_APP_SOURCE/docs/DESIGN.md)의 제1원칙인 **"작업이 먼저 보인다 — 장식보다 작업 시간·혼동·실수 가능성을 줄인다"**를 퀀트 연구 도구에 맞게 적용합니다.

### 2.1 토큰 정합화 ([design_system.py](file:///F:/QuantTrading/src/cryptoquanttrading/ui/design_system.py))
- **테마 4종 + 고대비 체계**
  - **다크(기본)**: 배경 `#101114` · 기본면 `#1b1c20` · 본문면 `#242936` · 강조 `#42b3c2`
  - **화이트**: 배경 `#f8f9fa` · 기본면 `#ffffff` · 강조 `#0ea5e9`
  - **베이지(추가)**: 배경 `#efe7da` · 기본면 `#f5eadb` · 본문면 `#fffaf2` · 강조 `#2f6f73` *(장시간 리서치 시 눈 피로 완화)*
  - **고대비(`Alt+H`)**: 배경 `#000000` · 강조 `#00E5FF` · 포커스 링 `#FFD400`
- **곡률(Radius) 3단계 엄수**:
  - `radius_button = 30` (또는 `height / 2`): 모든 버튼, 태그 알약, 목록 행 캡슐, 탭바
  - `radius_control = 16`, `radius_px = 16`: 카드, 입력창(`CqtTextField`), 콤보박스(`CqtComboBox`), 본문 패널(`CqtPageSurface`), 차트 영역
  - `radius_dialog = 18`, `quick_action_panel_radius = 24`: 대화상자, `⋯` 빠른 작업 메뉴
- **타이포 및 고정폭 규칙**:
  - 본문/버튼/라벨은 단일 산세리프(`sans_font_family`), **가격·수익률·수량·날짜/시간·SHA 해시**만 고정폭(`mono_font_family`: `Consolas`)으로 통일해 숫자 세로 줄맞춤을 보장합니다.
  - 최소 글자 크기 `11px`(`weak_font_px`) 준수, 모든 크기는 `font_scale` 배율을 거칩니다.
- **상태색 절제 원칙**:
  - 강조색(`accent`)은 화면당 **가장 중요한 실행 버튼 1개 + 활성 탭**에만 채워 시각적 초점을 고정합니다.
  - 상승/수익(`positive`)·하락/손실(`negative`)·경고(`warning`)·위험(`danger`)은 장식용이 아니라 수치 결과·안전 상태에만 사용하고, 아이콘/라벨과 함께 표시해 색만으로 의미를 전달하지 않습니다.

### 2.2 공통 컴포넌트 보강 (`src/cryptoquanttrading/ui/qml/components/`)
기존 10개 `Cqt*` 부품 외에 말빛 `DESIGN_SYSTEM.md` §3 검증 부품을 추가·표준화합니다.

| 컴포넌트 (신규/개선) | 역할 | 말빛 규격 및 적용 원칙 |
| :--- | :--- | :--- |
| `CqtPageHeader.qml` (신규) | 플로팅 상단 헤더 섬 | 최소 높이 `44~48`, 왼쪽(브랜드 + 안전 상태 알약 + 현재 탭 이름), 오른쪽(테마 토글 + `⋯` 버튼) |
| `CqtQuickActionsMenu.qml` (신규) | `⋯` 빠른 설정·도구 팝업 | 폭 `360`, 반경 `24`, 2열 알약 타일(글꼴 `가-`/`가+`, 모션 줄이기, 고대비, 저장 경로, 단축키 안내), 바깥 클릭/`Esc` 닫기 |
| `CqtSplitPane.qml` (신규) | 좌/우 분할 + 중앙 캡슐 핸들 | 폭 `16px` 조작 영역 가운데 `4×36px` 캡슐(`border` / hover·드래그 시 `4×48px` `accent`), 폭 좁을 때(1100px 미만) 반응형 전환 |
| `CqtStepFlowChip.qml` (신규) | 워크플로우 다음 단계 유도 알약 | 각 화면 완료 직후 다음 탭으로 선택 상태를 넘기는 1클릭 CTA (예: *"이 스냅샷으로 백테스트 →"*) |
| `CqtButton.qml` / `CqtCard.qml` / `CqtEmptyState.qml` (개선) | 일관된 알약/카드/빈 상태 | `CqtCard`를 말빛 `SettingsCard` 규격(제목→설명 4px→본문 16px, 우측 상단 액션 슬롯)으로 정돈하고 `radius_control=16` 반영 |

---

## 3. 전체 워크스페이스 골격 및 사용자 여정 재설계

```mermaid
flowchart LR
    S1["① 시세 준비<br/>(데이터 카탈로그)"] -->|"스냅샷 자동 전달<br/>(1클릭 CTA)"| S2["② 전략 백테스트<br/>(쉬운 폼 입력)"]
    S2 -->|"실행 즉시 차트 열기"| S3["③ 차트 · 비교<br/>(GPU 캔들 · 자산 · MDD)"]
    S2 -->|"실험 자동 연계"| S4["④ AI 리서치<br/>(팩트/루머 근거 검증)"]
    S1 -->|"스냅샷 드롭다운 연동"| S5["⑤ 실전 훈련<br/>(블라인드 리플레이)"]
    S1 -->|"스냅샷 드롭다운 연동"| S6["⑥ 모의투자 · 안전<br/>(가상 지갑 · 비상 정지)"]
```

### 3.1 상단 헤더 & 하단 플로팅 탭바 레이아웃
```
┌────────────────────────────────────────────────────────────────────────────┐
│  ( Q  크립토 퀀트 연구소  |  ● 모의투자 전용 )     ( [다크][화이트][베이지]  [⋯] )  │  ← 높이 44~48px 슬림 플로팅 헤더
├────────────────────────────────────────────────────────────────────────────┤
│  [알림 배너: 로딩 중 / 오류 발생 / 취소 시에만 표시 — 평상시 0px로 본문 공간 확보]   │
│ ┌────────────────────────────────────────────────────────────────────────┐ │
│ │  본문 작업면 (PageContentSurface · radius 16 · 내부 여백 16px)            │ │
│ │                                                                        │ │
│ │   · 좌측 설정/목록 패널 (340px)  ┃  우측 결과/차트/상세 패널 (유동 확장)    │ │
│ │                                4×36                                    │ │
│ │                                핸들                                    │ │
│ └────────────────────────────────────────────────────────────────────────┘ │
├────────────────────────────────────────────────────────────────────────────┤
│    (  ① 데이터   ② 백테스트   ③ 차트·비교   ④ 리서치   ⑤ 블라인드   ⑥ 모의투자  ) │  ← 플로팅 탭바 (높이 64~72px)
└────────────────────────────────────────────────────────────────────────────┘
```

- **헤더 경량화**: 평소 보이지 않아도 되는 글꼴 크기·모션 줄이기·고대비·저장 폴더·단축키는 우측 **`⋯` 메뉴**로 깔끔하게 수납합니다.
- **상태 배너(`StateBanner.qml`) 동작 개선**: 평소 `ready` 상태에서는 본문 위 공간을 차지하지 않고 헤더의 녹색 안전 알약으로만 상태를 표시하며, `loading`/`error`/`cancelled`일 때만 슬라이드로 펼쳐집니다(테스트용 `globalStateBanner` 객체와 메시지는 유지).
- **스냅샷 중앙 동기화**: `ResearchAppController`에 공통 `snapshotChoices` 목록 및 `selectedSnapshotId` 공유 상태를 추가해, 스냅샷을 하나 생성하면 모든 탭의 드롭다운에 즉시 반영됩니다.

---

## 4. 화면별(6개 탭) UI/UX 상세 설계안

### 탭 1 (`① 데이터`): 시세 불러오기 & 연구용 스냅샷 (`DataCatalogView.qml`)
- **레이아웃**: 좌(`360px` 스냅샷 생성 + 보유 목록) ↔ `CqtSplitPane` ↔ 우(선택 스냅샷 품질 카드 + 캔들 미리보기 표)
- **직관성 개선**:
  - 영문 `(예: BTCUSDT)` 대신 **인기 종목 빠른 선택 칩**: `비트코인(BTCUSDT)` · `이더리움(ETHUSDT)` · `솔라나(SOLUSDT)` + 직접 입력 가능.
  - 시간봉 한글 라벨: `1분봉`, `5분봉`, `15분봉`, `1시간봉`, `4시간봉`, `일봉`.
  - 조회 기간 빠른 칩: `최근 3일`, `최근 7일`, `최근 30일` (시작·종료 날짜 자동 계산).
  - 첫 사용자(`스냅샷 0건`)를 위해 우측 영역에 **`CqtEmptyState`**: *"아직 저장된 시세 데이터가 없습니다"* + **"샘플 데이터로 바로 시작하기"** 버튼(테스트용 결정적 캔들 스냅샷 1클릭 생성 또는 거래소 조회 안내).
  - 스냅샷을 선택하면 우측 상단에 강조 버튼 **"이 데이터로 백테스트 하기 →"** 배치.
  - 미리보기 표 헤더 완전 한글화: `시각 · 시가 · 고가 · 저가 · 종가 · 거래량`.

### 탭 2 (`② 백테스트`): 전략 실험실 (`BacktestView.qml`)
- **레이아웃**: 좌(`380px` 3단계 카드형 설정폼) ↔ `CqtSplitPane` ↔ 우(핵심 성과 KPI 4타일 + 최근 실행 내역 + 상세 요약)
- **직관성 개선**:
  - **1단계 · 데이터 고르기**: 수동 `snap_...` 입력창을 **스냅샷 드롭다운(`CqtComboBox`)**으로 교체(각 항목에 `BTCUSDT · 15분봉 · 35,040봉 · 기간` 표시). 고급 사용자용 ID 직접 입력은 접이식/인라인 지원.
  - **2단계 · 전략 & 쉬운 수치 입력**: `fast_period=5, slow_period=20` 문자열 직접 타이핑 대신 전략 선택에 맞춰 동적 한국어 입력 필드 제공:
    - `이동평균 교차(SMA Cross)`: **단기 이동평균 기간(봉)** · **장기 이동평균 기간(봉)** + 한 줄 설명(*"단기선이 장기선을 상향 돌파하면 매수, 하향 이탈하면 매도"*)
    - `단순 매수 보유(Buy & Hold)`: 추가 설정 없음(*"시작 시점에 전액 매수해 끝까지 보유하는 비교 기준선"*)
    - `돈치안 돌파(Donchian)`: **진입 채널 기간(고점)** · **청산 채널 기간(저점)**
    - `RSI 평균회귀`: **RSI 계산 기간** · **과매도 진입 기준(≤)** · **과매수 청산 기준(≥)**
    - *(내부적으로 `parameters_text` 형식으로 조합해 `BacktestViewModel`에 전달하므로 기존 엔진·테스트 계약 100% 호환)*
  - **3단계 · 투자 조건**: `시작 자본금(USDT)`, `수수료(%)` 또는 `bps` 쉬운 보조 설명(예: `10 bps = 0.10%`), `슬리피지`.
  - 실행 완료 시 우측 상단에 **"차트·비교 화면에서 자세히 보기 →"** 강조 버튼 제공.

### 탭 3 (`③ 차트·비교`): 차트 & 전략 비교 (`ChartsView.qml`)
- **레이아웃**: 상단 4개 요약 KPI 알약 + 줌/이동 바 | **좌 72% GPU 차트 3단 스택** (캔들+매매타점 비중 58%, 자산 곡선 22%, 최대 낙폭 20%) ↔ **우 28% 실행 기록 & 다중 전략 비교 사이드 패널** (`CqtSplitPane`)
- **직관성 개선**:
  - 기존 하단에 눌려 있던 비교 테이블을 우측 도킹 패널로 옮겨 **캔들 차트 세로 높이를 300px → 480px+ 수준으로 대폭 확보**.
  - 빈 상태일 때 `CqtEmptyState`: *"먼저 ② 전략 백테스트 탭에서 실험을 1회 실행하면 여기에 캔들과 매매 타점이 그려집니다"* + **"백테스트 탭으로 이동 →"**.
  - 공정성 경고(`comparisonWarningText`)를 한국어 알약 뱃지로 표시하며(기존 테스트 문구 `"초기 자본금"` 등 호환), 마우스 호버 시 OHLC·자산·낙폭 수치를 차트 좌측 상단 반투명 HUD 태그로 깔끔히 표시.

### 탭 4 (`④ AI 리서치`): 근거 검증 & 보고서 보관함 (`ResearchView.qml`)
- **레이아웃**: 말빛 `보관함(목록+상세)` 패턴 — 좌측 **실험/예측 이력 캡슐 목록** (`320px`) ↔ `CqtSplitPane` ↔ 우측 **시나리오 분석 & 근거 분리 검증 패널**
- **직관성 개선**:
  - 입력 폼 기본값 한글화 (`alpha-exp` → `예: 비트코인_이평선_실험1`, `fc-ui-001` → 자동 번호 부여 또는 한글 예시).
  - **근거 분리 시각화**: `검증된 사실(초록 뱃지)` vs `미확인 정보·루머(주황 경고 뱃지 · 확률 계산 반영 금지)`를 카드 상하/좌우로 명확히 분리.
  - 수정 이력(`revisionChainHeaderText`)을 시간순 타임라인 캡슐로 표시(기존 테스트 문자열 `"분석 수용됨"`, `"총 N회 수정"` 유지).

### 탭 5 (`⑤ 블라인드`): 실전 차트 감각 훈련 (`BlindReplayView.qml`)
- **레이아웃**: 좌 68% **미래 차단 GPU 캔들 차트 + 현재 지표 HUD(단기/장기 이평)** ↔ 우 32% **순차 훈련 카드(Step 1 → Step 2 → Step 3)**
- **직관성 개선**:
  - 상단에 **스냅샷 선택 드롭다운** 배치 + *"종목명·날짜 숨기기"* 스위치.
  - 우측 패널을 **3단계 잠금 흐름**으로 단순화:
    1. **1단계 · 예측 적고 잠그기**: 상승/횡보/하락 비율 + 진입 판단 + 무효화 조건 입력 후 `예측 잠그기` 클릭.
    2. **2단계 · 다음 캔들 1개 공개**: 잠그기 전까지 비활성화되어 실수 방지, 잠금 후 `→` 키 또는 버튼으로 1봉씩 공개.
    3. **3단계 · 나의 예측 성적표**: 누적 적중률·공개 진행도 표시(기존 `"채점 완료 N건"` 호환).

### 탭 6 (`⑥ 모의투자`): 가상 지갑 & 3중 안전장치 (`PaperRiskView.qml`)
- **레이아웃**: 상단 **가상 지갑 요약 카드 + 안전 뱃지** | 중단 좌(스냅샷 드롭다운 + AI 판단 모드 선택 + 1봉 실행) / 우(위험 관리 한도 & 통신 상태 + 비상 정지 제어) | 하단 판단·RiskGate 차단 기록
- **직관성 개선**:
  - AI 판단 모드 `rule_only` / `hybrid` / `ai_advisory`를 영문 코드 노출 없이 쉬운 설명 카드 3종(**규칙 기반 전용** / **규칙 + AI 검수** / **AI 참고 + 위험한도 강제**)으로 제공.
  - 통신 상태(`OK`/`OFFLINE`/`STALE` → `시세 피드: 연결 정상` 등 테스트 호환 문자열 유지)와 `모의 주문 0건 차단` 등 안전 뱃지 가독성 강화.
  - 비상 정지 해제/활성화 버튼에 위험 색상(`danger`) 및 한국어 안내 명확화.

---

## 5. 기존 테스트 및 안전 계약 호환성 보장 목록

개편 과정에서 아래 식별자와 계약을 100% 보존해 기존 UI 테스트 스위트(`test_ui_*.py`)와 무결성 검사를 깨지 않습니다.

- **QML `objectName` 보존**: `mainWindow`, `workspaceStack`, `simulationOnlyBadge`, `globalStateBanner`, `highContrastButton`, `fontDecreaseButton`, `fontIncreaseButton`, `reduceMotionCheck`, `snapshotListView`, `qualitySummaryText`, `btFinalEquityText`, `gpuCandlePlot`, `gpuEquityPlot`, `gpuDrawdownPlot`, `chartsLedgerSummaryText`, `comparisonWarningText`, `analystStatusText`, `revisionChainHeaderText`, `blindCandlePlot`, `blindScorecardText`, `paperSafetyBadgeText`, `paperConnectionHealthText`, `paperWalletMetricsText`.
- **ViewModel / Controller 호환**: `ResearchAppController.selectTab(0..5)` 인덱스, `executeBacktest(...)` 인자 시그니처, `core/` AST 순수성(UI/Qt 의존성 완전 분리 유지), `live_trading_enabled: false`.

---

## 6. 단계별 구현 계획 (3단계 세부 일정)

1. **3A · 파운데이션 & 공통 부품 구축**
   - [design_system.py](file:///F:/QuantTrading/src/cryptoquanttrading/ui/design_system.py)에 말빛 `BEIGE` 테마 추가, `radius_control=16` 정합화, `WorkspaceTab` 라벨(`①~⑥`) 정비.
   - `CqtPageHeader`, `CqtQuickActionsMenu`, `CqtSplitPane`, `CqtStepFlowChip` QML 부품 작성 및 `CqtButton`/`CqtCard` 다듬기.
   - `ResearchAppController` / `Bridge`에 전역 스냅샷 선택 목록·탭 간 원클릭 전환 헬퍼 추가.
2. **3B · 쉘([Main.qml](file:///F:/QuantTrading/src/cryptoquanttrading/ui/qml/Main.qml)) & 핵심 흐름 3탭 개편**
   - 슬림 헤더 + `⋯` 빠른 메뉴 + 플로팅 탭바 + 조건부 `StateBanner`.
   - `DataCatalogView`, `BacktestView`(스냅샷 드롭다운 + 전략별 쉬운 숫자 폼), `ChartsView`(우측 도킹 비교 패널 + 확대된 차트 캔버스) 개편.
3. **3C · 리서치 · 훈련 · 모의투자 3탭 개편 & 전체 검증**
   - `ResearchView`, `BlindReplayView`, `PaperRiskView` 한국어 용어·단계별 흐름 적용.
   - 전체 `verify_windows_release.ps1` + 신규 스냅샷 드롭다운/테마(Beige 포함)/화면 간 연결 테스트 추가 + 실창 QML 시각/렌더 검증.
