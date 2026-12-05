import { expect, test } from "@playwright/test";

test("mobile holdings validate, save, reload, edit and confirm removal", async ({ page, request }) => {
  page.setDefaultTimeout(8000);
  const symbol = "000660";
  const holdings = "/api/situation/desk/holdings";
  const prior = (await (await request.get(holdings)).json()).items.find((row: { symbol: string }) => row.symbol === symbol);

  try {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/");
    const openHoldings = () => page.getByText("보유 종목 노출", { exact: true }).click();
    await openHoldings();
    const section = page.getByRole("region", { name: "보유 종목과 노출" });
    const quantity = section.getByLabel("보유 수량", { exact: true });
    const instrument = section.getByRole("combobox", { name: "보유 종목", exact: true });
    const save = section.getByRole("button", { name: "보유 수량 저장" });
    await instrument.selectOption(symbol);
    await quantity.fill("0");
    await save.click();
    await expect(section.getByRole("alert")).toContainText("0보다 큰 수량");
    await expect(quantity).toBeFocused();
    await quantity.fill("1.125");
    await save.click();
    await expect(section.getByRole("status")).toHaveText("보유 수량을 저장했어요.");
    const position = section.getByRole("listitem").filter({ has: page.getByRole("heading", { name: /SK하이닉스/ }) });
    await expect(position).toContainText("1.125");

    await page.reload();
    await openHoldings();
    await expect(position).toContainText("1.125");
    await position.getByRole("button", { name: "SK하이닉스 수량 수정" }).click();
    await expect(quantity).toHaveValue("1.125");
    await expect(instrument).toBeDisabled();
    await quantity.fill("2.5");
    await save.click();
    await expect(position).toContainText("2.5");

    await page.route("**/api/situation/desk/holdings/refresh", async (route) => {
      const data = await (await request.get(holdings)).json();
      data.items = data.items.map((row: { symbol: string }) => row.symbol !== symbol ? row : {
        ...row, value: 250000, status: "delayed", quote: { price: "100000", observed_at: "2026-12-03T06:30:00Z", source: "테스트 종가" },
      });
      data.totals = [{ currency: "KRW", value: 250000 }, { currency: "USD", value: 200 }];
      await route.fulfill({ json: data });
    });
    await section.getByRole("button", { name: "보유 시세 받기" }).click();
    await expect(section.getByRole("status")).toHaveText("보유 종목의 마감 시세를 확인했어요.");
    await expect(position).toContainText("테스트 종가");
    await expect(section.getByText("200 USD", { exact: true })).toBeVisible();

    await position.getByRole("button", { name: "SK하이닉스 삭제", exact: true }).click();
    await position.getByRole("button", { name: "취소", exact: true }).click();
    await expect(position).toBeVisible();
    await position.getByRole("button", { name: "SK하이닉스 삭제", exact: true }).click();
    await position.getByRole("button", { name: "보유 기록 삭제" }).click();
    await expect(position).toHaveCount(0);
    await page.reload();
    await openHoldings();
    await expect(section).toBeVisible();
    await expect(position).toHaveCount(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  } finally {
    if (prior) await request.put(`${holdings}/${symbol}`, { data: { quantity: prior.quantity }, timeout: 3000 });
    else await request.delete(`${holdings}/${symbol}`, { timeout: 3000 });
  }
});

test("desktop exercise and two-round minutes persist without changing official scenarios", async ({ page }) => {
  await page.goto("/scenarios");
  const official = page.getByTestId("scenario-cards-grid");
  const officialBefore = await official.innerText();
  const lab = page.getByRole("region", { name: "시장 가정 실험" });
  await lab.getByLabel("실험할 가정").selectOption("rates_up");
  await lab.getByRole("button", { name: "가정 실험 실행" }).click();
  const result = page.getByRole("article", { name: "저장된 가정 실험 결과" });
  await expect(result.getByRole("heading", { name: "미국 기준금리 0.5%p 인상" })).toBeVisible();
  if (await result.getByRole("heading", { name: "관측 자료 기준" }).count()) {
    await expect(result.getByRole("heading", { name: "가정을 더한 결과" })).toBeVisible();
    await result.getByText("본부별 변화 보기", { exact: true }).click();
    await expect(result.getByText("관측한 가격은 바꾸지 않아요.")).toBeVisible();
  } else {
    await expect(result.getByText(/확정된 실제 시세가 없어/)).toBeVisible();
  }
  await result.getByRole("button", { name: "토론 시작", exact: true }).click();
  await expect(result.getByRole("heading", { name: "1라운드 · 근거 제시" })).toBeVisible();
  await expect(result.getByRole("heading", { name: "2라운드 · 반론" })).toBeVisible();
  await expect(result.getByRole("heading", { name: "비서실장 정리" })).toBeVisible();
  expect(await official.innerText()).toBe(officialBefore);
  await page.reload();
  await expect(result.getByRole("heading", { name: "비서실장 정리" })).toBeVisible();
});

test("mobile report archive distinguishes reconstruction from a missing close", async ({ page }) => {
  const stamp = "2026-12-03T00:00:00+00:00";
  const base = { kind: "kr_pre", label: "한국장 개장 전", status: "ready", missed: true,
    scheduled_at: stamp, created_at: "2026-12-03T02:00:00+00:00", analysis: null,
    observations: [{ symbol: "KOSPI", observed_at: stamp, source: "지연 일봉", close: 5000, change_pct: 1.1 }] };
  await page.route("**/api/situation/desk/reports", (route) => route.fulfill({ json: {
    reports: [{ ...base, id: "restored" }, { ...base, id: "absent", label: "미국장 마감 후", status: "unavailable", observations: [] }],
    next_at: stamp, next_label: "미국장 개장 전", collecting: false,
  }}));
  await page.route("**/api/situation/desk/reports/analysis", (route) => route.fulfill({ json: {
    mode: "budget_fallback", summary: "확정 마감 자료를 비교했어요.", watch: "다음 마감 방향을 확인하세요.",
  }}));
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByText("정기 보고", { exact: true }).click();
  const detail = page.getByRole("article", { name: "선택한 정기 보고" });
  await expect(detail).toContainText("부재중 보고");
  await expect(detail).toContainText("복원");
  await detail.getByRole("button", { name: "AI 심층 해설 요청" }).click();
  await expect(detail).toContainText("일일 한도 도달 · 규칙 기반");
  await page.getByRole("button", { name: /미국장 마감 후.*자료 없음/ }).click();
  await expect(detail).toContainText("다른 날 가격으로 대신하지 않아요.");
  await expect(detail.getByRole("button", { name: /해설 요청/ })).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});
