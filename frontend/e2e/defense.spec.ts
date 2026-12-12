import { expect, test } from "@playwright/test";

test("ML модель вычисляет новых соседей по нажатию", async ({ page }) => {
  await page.goto("/methodology");
  const inference = page.waitForResponse((response) => response.url().includes("/api/ml/neighbors") && response.ok());
  await page.getByRole("button", { name: "Вычислить соседей" }).click();
  const model = await (await inference).json();
  expect(model.computed_at_request).toBe(true);
  expect(model.vocabulary).toBeGreaterThan(0);
  await expect(page.getByText(/Модель:.*словарь/)).toContainText(`Модель: ${model.vector_size} измерений`);
  await expect(page.getByText(/Модель:.*словарь/)).toContainText(`словарь ${model.vocabulary.toLocaleString("ru-RU")} слов`);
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
