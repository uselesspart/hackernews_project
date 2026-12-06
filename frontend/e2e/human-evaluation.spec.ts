import { expect, test } from "@playwright/test";

test("человеческие метрики доступны в демо с правильными знаменателями", async ({ page }) => {
  await page.goto("/methodology#human-evaluation");
  const section = page.getByRole("region", { name: "Проверка на человеческой разметке" });
  await expect(section.getByRole("heading", { level: 2 })).toBeVisible();
  await expect(section.getByRole("table", { name: "Объём независимой проверки" })).toContainText("145");
  await expect(section.getByRole("table", { name: "Объём независимой проверки" })).toContainText("400");
  await expect(section.getByRole("table", { name: "Test macro-F1 по трём классам" })).toContainText("0.413");
  await expect(section).toContainText("50/91");
  await expect(section).toContainText("одного разметчика");
  await expect(section).toContainText("Аспектный VADER не обошёл");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});
