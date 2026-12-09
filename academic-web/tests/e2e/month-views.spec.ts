import { expect, test } from '@playwright/test';

/**
 * Design/10 T3 (agenda/month/week/day) and P7 (list/board/calendar):
 * the month grid must be reachable in both Time → Kalendář and Plan.
 */
test('month views render and navigate in Calendar and Plan', async ({ page }) => {
  test.setTimeout(120_000);

  await page.goto('/');
  const enter = page.getByRole('button', { name: /Enter workspace|Unlock workspace/ });
  if (await enter.isVisible().catch(() => false)) await enter.click();

  const primary = page.getByRole('navigation', { name: 'Primary', exact: true });
  await primary.getByRole('link', { name: 'Kalendář', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Kalendář.', exact: true })).toBeVisible();

  await page.getByRole('link', { name: 'Měsíc · Month', exact: true }).click();
  const grid = page.locator('[aria-label="Calendar month grid"]');
  await expect(grid).toBeVisible();
  await expect(grid.locator('.day-cell')).toHaveCount(42);
  const monthBefore = await page.locator('.month-view h2').innerText();
  await page.getByRole('button', { name: 'Next', exact: true }).click();
  await expect.poll(() => page.locator('.month-view h2').innerText()).not.toBe(monthBefore);

  // A day cell drills into the day timeline (all views stay on one URL-driven page).
  await grid.getByRole('button', { name: /^Open \d{4}-\d{2}-\d{2}$/ }).first().click();
  await expect(page.locator('[aria-label="Day timeline"]')).toBeVisible();

  await primary.getByRole('link', { name: 'Plán', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Plán.', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Kalendar · Calendar', exact: true }).click();
  const planGrid = page.locator('[aria-label="Commitment month grid"]');
  await expect(planGrid).toBeVisible();
  await expect(planGrid.locator('.day-cell')).toHaveCount(42);
});
