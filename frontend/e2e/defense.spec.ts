import { expect, test } from "@playwright/test";

test("ML модель вычисляет новых соседей по нажатию", async ({ page }) => {
  await page.goto("/methodology");
  await page.getByRole("button", { name: "Вычислить соседей" }).click();
  await expect(page.getByText(/Модель: 50 измерений/)).toBeVisible();
  await expect(page.getByText(/словарь 33/)).toBeVisible();
  await page.getByLabel("Технология", { exact: true }).selectOption("python");
  await page.getByRole("button", { name: "Вычислить соседей" }).click();
  await expect(page.getByText(/Модель: 50 измерений/)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test("рейтинг переключается и категория сохраняется в URL", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Показатель", { exact: true }).selectOption("irr");
  await expect(page.getByRole("list", { name: "Рейтинг технологий" })).toBeVisible();
  await page.goto("/category/programming_language");
  await expect(page.getByLabel("Категория", { exact: true })).toHaveValue("programming_language");
  await page.reload();
  await expect(page.getByLabel("Категория", { exact: true })).toHaveValue("programming_language");
});
