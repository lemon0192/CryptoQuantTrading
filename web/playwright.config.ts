import { defineConfig } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const port = Number(process.env.CQT_E2E_PORT || 18765);
const devWebPort = process.env.CQT_E2E_DEV_WEB_PORT;
const dataDir = process.env.CQT_E2E_DATA_DIR || "/tmp/opencode/cqt-e2e-data";

function findChromium(): string | undefined {
  const roots = ["/opt/pw-browsers", `${process.env.HOME || ""}/.cache/ms-playwright`];
  for (const root of roots) {
    if (!fs.existsSync(root)) continue;
    for (const entry of fs.readdirSync(root)) {
      if (entry.startsWith("chromium")) {
        const candidate = path.join(root, entry, "chrome-linux64", "chrome");
        if (fs.existsSync(candidate)) return candidate;
        const alt = path.join(root, entry, "chrome-linux", "chrome");
        if (fs.existsSync(alt)) return alt;
      }
    }
  }
  return undefined;
}

const executablePath = findChromium();
const apiServer = {
  command: `CQT_DATA_DIR=${JSON.stringify(dataDir)} python -m uvicorn --factory cryptoquanttrading.web.app:create_app --host 127.0.0.1 --port ${port}`,
  cwd: "..",
  url: `http://127.0.0.1:${port}/api/health`,
  reuseExistingServer: false,
  timeout: 25_000,
};

export default defineConfig({
  testDir: "./tests/e2e",
  timeout: 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  use: {
    baseURL: `http://127.0.0.1:${devWebPort || port}`,
    headless: true,
    launchOptions: executablePath ? { executablePath } : undefined,
  },
  webServer: devWebPort ? [apiServer, {
    command: `npm exec vite -- --host 127.0.0.1 --port ${Number(devWebPort)} --strictPort`,
    env: { CQT_VITE_API_PORT: String(port) },
    url: `http://127.0.0.1:${devWebPort}`,
    reuseExistingServer: false,
    timeout: 25_000,
  }] : apiServer,
});
