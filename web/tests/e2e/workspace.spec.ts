import { expect, test } from "@playwright/test";

test.describe("White House Trading Situation Room E2E", () => {
  test("walks through PDB Executive Brief, Chart Surveillance, Intel Decoding, and Chief-of-Staff Q&A", async ({
    page,
  }) => {
    const errors: string[] = [];
    page.on("pageerror", (err) => errors.push(err.message));

    // 1. Operations overview and expandable Executive Brief (Home)
    await page.goto("/");
    await expect(page.getByText("백악관 트레이딩 상황실")).toBeVisible();
    await expect(page.getByText("실거래 주문 원천 차단 · 읽기 전용 시세 관제")).toBeVisible();
    await expect(page.getByRole("heading", { name: "지금 상황" })).toBeVisible();
    await expect(page.getByText("자동매매 미연결")).toBeVisible();
    await expect(page.getByTestId("vip-three-lines")).toHaveCount(0);
    await page.getByText("왜 이렇게 판단했나요?", { exact: true }).click();
    await expect(page.getByTestId("vip-three-lines")).toContainText("핵심 본질");
    await expect(page.getByTestId("redteam-invalidation")).toContainText("판단 폐기 기준선");
    await expect(page.getByTestId("invalidation-watch-badge")).toBeVisible();
    await expect(page.getByTestId("timeframe-consensus")).toBeVisible();
    await expect(page.getByTestId("source-status-strip")).toHaveCount(0);
    await page.getByTestId("toggle-evidence-btn").click();
    await expect(page.getByTestId("evidence-trace-list")).toBeVisible();

    // Switch symbol to ETHUSDT & timeframe to 4h
    await page.getByRole("button", { name: /^관제 종목 / }).click();
    const marketPicker = page.getByRole("dialog", { name: "관제 종목 선택" });
    await marketPicker.getByRole("button", { name: "코인", exact: true }).click();
    await marketPicker.getByRole("button", { name: "이더리움 ETHUSDT" }).click();
    await expect(page.getByTestId("vip-three-lines")).toContainText("ETHUSDT");
    await page.locator("#global-timeframe-select").selectOption("4h");
    await expect(page.getByTestId("vip-three-lines")).toContainText("4h");

    // 2. Desk 1 & 2 Chart & Anomaly Surveillance
    await page.getByRole("link", { name: /제1·2본부 · 차트 & 이상 매매/ }).click();
    await expect(page).toHaveURL(/\/surveillance/);
    await expect(page.getByTestId("surveillance-price-chart")).toBeVisible();
    await expect(page.getByTestId("surveillance-volume-chart")).toBeVisible();
    await expect(page.getByTestId("surveillance-rsi-chart")).toBeVisible();
    await expect(page.getByText("제1본부 보조지표 한국어 판독")).toBeVisible();
    await expect(page.getByTestId("anomaly-log-panel")).toBeVisible();

    // 3. Desk 3, 4 & 5 Official Remarks & Intel Verification
    await page.getByRole("link", { name: /제3·4·5본부 · 발언 해독 & 첩보/ }).click();
    await expect(page).toHaveURL(/\/intelligence/);
    await page.getByRole("button", { name: "예시 채우기: 완화적 공직자 발언" }).click();
    const aiCheckbox = page.locator("#intel-use-ai");
    if (await aiCheckbox.isChecked()) {
      await aiCheckbox.uncheck();
    }
    await page.getByRole("button", { name: "상황실 접수 및 해독" }).click();
    await expect(page.getByText("미 연준 부의장 (예시)").first()).toBeVisible();

    // Filter quarantined rumors
    await page.getByRole("button", { name: "3급 격리 루머" }).click();
    await expect(page.getByTestId("intel-dossier-card").first()).toContainText("3급");

    // 4. Chief of Staff: 3 Future Scenarios & Direct Q&A
    await page.getByRole("link", { name: /비서실장실 · 시나리오 & 문답/ }).click();
    await expect(page).toHaveURL(/\/scenarios/);
    await expect(page.getByTestId("scenario-cards-grid")).toBeVisible();

    await page
      .locator("#vip-question-input")
      .fill("현재 이더리움 지지선과 공직자 발언 교차검증 결과를 보고해 주세요.");
    await page.getByRole("button", { name: "참모단에게 질문하기" }).click();
    await expect(page.getByTestId("staff-qa-log")).toContainText(
      "현재 이더리움 지지선과 공직자 발언 교차검증 결과를 보고해 주세요.",
    );

    // 5. Accessibility modal check
    await page.getByRole("button", { name: "화면 및 접근성 설정" }).click();
    await expect(page.getByRole("dialog", { name: "화면 · 접근성 설정" })).toBeVisible();
    await page.getByRole("button", { name: /라이트 모드/ }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
    await page.getByRole("button", { name: /다크 슬레이트/ }).click();
    await page.getByRole("button", { name: "닫기" }).click();

    expect(errors).toEqual([]);
  });

  test("browses markets by keyboard and selects separate daily indexes, shares, and ETFs on mobile", async ({ page }) => {
    const before = await (await page.request.get("/api/situation")).json();
    try {
      await page.setViewportSize({ width: 390, height: 844 });
      await page.goto("/");
      const trigger = page.getByRole("button", { name: /^관제 종목 / });
      const picker = page.getByRole("dialog", { name: "관제 종목 선택" });
      await expect(trigger).toBeEnabled();
      await trigger.focus();
      await page.keyboard.press("Enter");
      await expect(picker).toBeVisible();
      await page.keyboard.press("Escape");
      await expect(picker).toBeHidden();
      await expect(trigger).toBeFocused();

      for (const [market, group, option, symbol, label] of [
        ["한국 시장", "주요 지수", "코스피 KOSPI", "KOSPI", "코스피"],
        ["한국 시장", "개별 종목", "삼성전자 005930", "005930", "삼성전자"],
        ["미국 시장", "주요 지수", "나스닥 100 지수 NDX", "NDX", "나스닥 100 지수"],
        ["미국 시장", "ETF", "나스닥 100 ETF QQQ", "QQQ", "나스닥 100 ETF (QQQ)"],
      ]) {
        const priorLabel = await trigger.locator("strong").innerText();
        await trigger.click();
        await picker.getByRole("button", { name: market, exact: true }).click();
        await expect(trigger.locator("strong")).toHaveText(priorLabel);
        await picker.getByRole("region", { name: group, exact: true }).getByRole("button", { name: option, exact: true }).click();
        await expect(picker).toBeHidden();
        await expect(trigger).toBeEnabled();
        await expect(trigger).toContainText(label);
        const unit = page.getByRole("combobox", { name: "시간 단위" });
        await expect(unit).toHaveValue("1d");
        await expect(unit).toBeDisabled();
        const selected = await (await page.request.get("/api/situation")).json();
        expect(selected).toMatchObject({ symbol, timeframe: "1d", live_trading_enabled: false });
      }

      await page.reload();
      await expect(trigger).toContainText("나스닥 100 ETF (QQQ)");
      await expect(page.getByRole("button", { name: "새 자료 받기" })).toBeVisible();
    } finally {
      await page.request.put("/api/situation/context", { data: { symbol: before.symbol, timeframe: before.timeframe } });
    }
  });
});
