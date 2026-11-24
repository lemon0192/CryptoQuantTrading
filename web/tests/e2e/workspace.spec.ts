import { expect, test } from "@playwright/test";

test.describe("CryptoQuantTrading 6+1 Web Workspace E2E", () => {
  test("walks through all 6 tabs + cockpit + accessibility settings cleanly", async ({ page }) => {
    const errors: string[] = [];
    page.on("pageerror", (err) => errors.push(err.message));

    await page.goto("/catalog");

    // Safety banner always present
    await expect(page.getByText("모의투자 전용 · 읽기 전용 시세 · 실거래 주문 차단")).toBeVisible();

    // 1. Data Catalog: empty state -> sample data
    await expect(page.getByText("저장된 스냅샷이 아직 없어요")).toBeVisible();
    await page.getByRole("button", { name: "샘플 데이터로 바로 시작" }).first().click();
    await expect(page.getByText(/저장된 스냅샷 목록 \(1\)/)).toBeVisible();
    await expect(page.getByText("스냅샷 캔들 미리보기 (상위 20봉)")).toBeVisible();

    // Navigate via next-step button to ② Backtest
    await page.getByRole("button", { name: "다음 단계: ② 전략 백테스트" }).click();
    await expect(page).toHaveURL(/\/backtest/);

    // 2. Backtest: run donchian_breakout with strategy form + buy_and_hold
    await page.getByLabel("매매 전략").selectOption("donchian_breakout");
    await expect(page.getByLabel(/진입 채널 기간/)).toBeVisible();
    await page.getByRole("button", { name: "백테스트 실행" }).click();
    await expect(page.getByText(/최근 실행 성과 KPI/)).toBeVisible();

    await page.getByLabel("매매 전략").selectOption("buy_and_hold");
    await page.getByRole("button", { name: "백테스트 실행" }).click();
    await expect(page.getByText("실행 이력 (2)")).toBeVisible();

    await page.getByRole("button", { name: "다음 단계: ③ 차트 · 비교" }).click();
    await expect(page).toHaveURL(/\/charts/);

    // 3. Charts & Comparison: 3-tier chart containers & comparison table
    await expect(page.getByTestId("chart-candles")).toBeVisible();
    await expect(page.getByTestId("chart-equity")).toBeVisible();
    await expect(page.getByTestId("chart-drawdown")).toBeVisible();
    await expect(page.getByText("다중 실행 성과 비교 (2)")).toBeVisible();

    await page.getByRole("button", { name: "다음 단계: ④ AI 리서치" }).click();
    await expect(page).toHaveURL(/\/research/);

    // 4. AI Research: archive + fact/rumor evidence + scenario + revision + export
    await page.getByLabel("실험 이름").fill("플레이라이트_검증");
    await page.getByRole("button", { name: "최근 백테스트 실험 보관" }).click();
    await expect(page.getByText("보관된 실험 (1)")).toBeVisible();

    await page.getByLabel("근거 요약").fill("거래량 증가 공식 데이터 확인");
    await page.getByLabel("출처").fill("거래소 통계");
    await page.getByRole("button", { name: "근거 등록" }).click();
    await expect(page.getByText("수용된 사실 근거 (1)")).toBeVisible();

    await page.getByLabel("근거 요약").fill("미확인 소문 유포");
    await page.getByLabel("출처").fill("익명 채널");
    await page.getByLabel(/검증된 사실/).uncheck();
    await page.getByRole("button", { name: "근거 등록" }).click();
    await expect(page.getByText("격리된 루머·미확인 (1)")).toBeVisible();

    await page.getByRole("button", { name: "시나리오 분석 실행" }).click();
    await expect(page.getByText(/분석 수용됨/)).toBeVisible();

    await page.getByLabel("수정 사유").fill("보수적 관망 유지");
    await page.getByRole("button", { name: "예측 수정 기록" }).click();
    await expect(page.getByText("v2")).toBeVisible();

    await page.getByRole("button", { name: /보고서 내보내기/ }).click();
    await expect(page.getByRole("link", { name: /JSON 내려받기/ })).toBeVisible();

    await page.getByRole("button", { name: "다음 단계: ⑤ 블라인드 훈련" }).click();
    await expect(page).toHaveURL(/\/blind/);

    // 5. Blind Replay: start -> reveal blocked -> lock -> reveal succeeds
    await page.getByRole("button", { name: "블라인드 훈련 시작" }).click();
    await expect(page.getByTestId("chart-candles")).toBeVisible();

    await page.getByRole("button", { name: "1봉 공개" }).click();
    await expect(page.getByText(/예측 잠금 전 다음 봉 공개 차단/)).toBeVisible();

    await page.getByRole("button", { name: "예측 잠금" }).click();
    await page.getByRole("button", { name: "1봉 공개" }).click();
    await expect(page.getByText("blind_01")).toBeVisible();

    await page.getByRole("button", { name: "다음 단계: ⑥ 모의투자 · 안전" }).click();
    await expect(page).toHaveURL(/\/paper/);

    // 6. Paper Risk: mode cards, emergency stop & clear, outage simulation
    await expect(page.getByText("판단 모드 선택 (3종)")).toBeVisible();
    await page.getByRole("button", { name: /규칙 기반 전용/ }).click();
    await page.getByRole("button", { name: "비상 정지 발동" }).click();
    await expect(page.getByText(/비상 정지 중/)).toBeVisible();
    await page.getByRole("button", { name: "비상 정지 해제" }).click();
    await expect(page.getByText(/정상 운영/)).toBeVisible();
    await page.getByRole("button", { name: "피드 장애 폴백 시뮬레이션" }).click();

    // 7. Settings modal & Macro Cockpit toggle
    await page.getByRole("button", { name: "화면 및 접근성 설정" }).click();
    await page.getByLabel("색상 테마").selectOption("light");
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
    await page.getByRole("button", { name: "닫기", exact: true }).click();

    await page.getByRole("button", { name: "매크로 콕핏" }).click();
    await expect(page).toHaveURL(/\/cockpit/);
    await expect(page.getByText("매크로 콕핏 · 통합 상황실")).toBeVisible();
    await page.getByLabel("AI 참모 질문").fill("현재 비트코인 거시 환경은?");
    await page.getByRole("button", { name: "질문", exact: true }).click();
    await expect(page.getByText("현재 비트코인 거시 환경은?")).toBeVisible();

    await page.setViewportSize({ width: 390, height: 844 });
    await expect(page.getByText("모의투자 전용 · 읽기 전용 시세 · 실거래 주문 차단")).toBeVisible();

    expect(errors).toEqual([]);
  });
});
