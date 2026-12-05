import { expect, test } from "@playwright/test";

test("карта на главной выбирает технологию клавиатурой и открывает профиль", async ({ page }) => {
  await page.goto("/");
  const atlas = page.getByRole("region", { name: "Контексты обсуждений" });
  const python = atlas.getByRole("link", { name: /^Python:/ });
  await python.focus();
  await expect(atlas.getByRole("link", { name: "Python", exact: true })).toBeVisible();
  await python.press("Enter");
  await expect(page).toHaveURL(/\/tech\/python$/);
  await expect(page.getByRole("heading", { level: 1, name: "Python" })).toBeVisible();
});

test("шрифт и навигация работают с локальными ресурсами", async ({ page }) => {
  const remote: string[] = [];
  page.on("request", (request) => {
    if (!new URL(request.url()).hostname.match(/^(127\.0\.0\.1|localhost)$/)) remote.push(request.url());
  });
  await page.goto("/");
  await page.evaluate(() => document.fonts.ready);
  expect(await page.evaluate(() => document.fonts.check('16px "Golos Text"'))).toBe(true);
  await page.getByRole("navigation", { name: "Основная навигация" }).getByRole("link", { name: "Сравнение" }).click();
  await expect(page).toHaveURL(/\/compare$/);
  expect(remote).toEqual([]);
});
