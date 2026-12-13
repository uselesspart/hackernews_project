import { expect, test } from "@playwright/test";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const meta = require("../src/test/fixtures/meta.json");
const rust = require("../src/test/fixtures/profile-rust.json");
const fossil = require("../src/test/fixtures/profile-fossil.json");
const stories = require("../src/test/fixtures/stories-rust.json");
const techs = require("../src/test/fixtures/techs.json");

test.use({ storageState: { cookies: [], origins: [] } });

test.beforeEach(async ({ page }) => {
  await page.route((url) => url.pathname.startsWith("/api/"), async (route) => {
    const path = new URL(route.request().url()).pathname;
    const body = path === "/api/meta" ? meta : path === "/api/techs" ? techs
      : path === "/api/techs/rust" ? rust : path === "/api/techs/fossil" ? fossil
      : path === "/api/techs/python" ? { ...rust, key: "python", name: "Python" }
      : path.endsWith("/stories") ? stories : path.endsWith("/timeline") ? { points: [] }
      : path.endsWith("/forecast") ? { status: "not_computed", weeks: 0, mentions: 0 }
      : path === "/api/evaluation" ? { status: "not_available" }
      : path === "/api/techs/suggest" ? [] : undefined;
    await route.fulfill({ status: body ? 200 : 404, json: body ?? { detail: "Not found" } });
  });
});

test("switches both ways and keeps the language after navigation and reload", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(page.getByRole("button", { name: "English" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("How Hacker News");
  await page.getByRole("button", { name: "Русский" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Как Hacker News");
  await page.getByRole("navigation", { name: "Основная навигация" }).getByRole("link", { name: "Сравнение" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Сравнение технологий");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("lang", "ru");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Сравнение технологий");
  await page.getByRole("button", { name: "English" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Compare technologies");
  await expect(page).toHaveTitle("Compare technologies — technologies on Hacker News");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
});

test("English pages have translated interface text and accessibility labels", async ({ page }) => {
  for (const path of ["/", "/explore", "/compare", "/methodology", "/tech/rust", "/tech/fossil", "/tech/unknown", "/missing"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByRole("button", { name: "English" })).toHaveAttribute("aria-pressed", "true");
    // The Russian button's name is deliberately in its own language.
    await expect(page.locator("body")).not.toContainText(/[А-Яа-яЁё]/);
    const labels = await page.locator("[aria-label]").evaluateAll((elements) => elements
      .filter((element) => element.getAttribute("lang") !== "ru")
      .map((element) => element.getAttribute("aria-label")).join(" "));
    expect(labels).not.toMatch(/[А-Яа-яЁё]/);
  }
});

test("language controls fit in the top right at desktop, tablet and phone sizes", async ({ page }) => {
  for (const width of [1440, 1024, 1000, 768, 390, 320]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/tech/rust");
    await expect(page.getByRole("heading", { level: 1, name: "Rust" })).toBeVisible();
    for (const language of ["ru", "en"]) {
      await page.getByRole("button", { name: language === "ru" ? "Русский" : "English" }).click();
      const bounds = await page.getByRole("group", { name: language === "ru" ? "Язык интерфейса" : "Interface language" }).boundingBox();
      expect(bounds).not.toBeNull();
      expect(bounds!.x + bounds!.width).toBeLessThanOrEqual(width);
      expect(bounds!.y).toBeLessThan(80);
      for (const name of ["English", "Русский"]) {
        const button = await page.getByRole("button", { name }).boundingBox();
        expect(button!.width).toBeGreaterThanOrEqual(44);
        expect(button!.height).toBeGreaterThanOrEqual(44);
      }
      const overlaps = await page.locator("header").first().evaluate((header) => {
        const input = header.querySelector("input")!.getBoundingClientRect();
        const controls = [...header.querySelectorAll("button")].map((button) => button.getBoundingClientRect());
        return controls.some((control) => input.right > control.left && input.left < control.right);
      });
      expect(overlaps).toBe(false);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    }
  }
});

test("language buttons work with the keyboard and preserve theme and search input", async ({ page }) => {
  await page.goto("/tech/rust");
  const search = page.getByRole("combobox", { name: "Find a technology" });
  await search.fill("golang");
  await page.getByRole("button", { name: /^Theme:/ }).click();
  const theme = await page.locator("html").getAttribute("data-theme");
  await page.getByRole("button", { name: "Русский" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("combobox", { name: "Найти технологию" })).toHaveValue("golang");
  await expect(page.locator("html")).toHaveAttribute("data-theme", theme!);
  await page.keyboard.press("Shift+Tab");
  await page.keyboard.press("Space");
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(page.getByRole("combobox", { name: "Find a technology" })).toHaveValue("golang");
  await expect(page).toHaveURL(/\/tech\/rust$/);
});
