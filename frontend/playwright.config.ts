import { defineConfig, devices } from "@playwright/test";

// E2E идут против настоящего API: перед запуском поднимите его (README фронтенда, раздел «Тесты»)
const baseURL = process.env.HN_DEMO_URL ?? "http://127.0.0.1:5173";

export default defineConfig({
  testDir: "e2e",
  use: {
    baseURL,
    // Existing journeys assert the Russian interface. Language tests start with empty storage.
    storageState: { cookies: [], origins: [{ origin: new URL(baseURL).origin,
      localStorage: [{ name: "language", value: "ru" }] }] },
  },
  webServer: process.env.HN_DEMO_URL ? undefined : {
    command: "npm run dev",
    url: "http://127.0.0.1:5173",
    reuseExistingServer: true,
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "mobile", use: { ...devices["Pixel 5"] } },
  ],
});
