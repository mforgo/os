import { expect, test } from '@playwright/test';

test('opens the workspace and navigates the primary views', async ({ page }) => {
  const pageErrors: string[] = [];
  const serverErrors: string[] = [];
  page.on('pageerror', (error) => pageErrors.push(error.message));
  page.on('response', (response) => {
    if (response.status() >= 500) serverErrors.push(`${response.status()} ${response.url()}`);
  });

  await page.goto('/');
  await expect(page).toHaveTitle('Academic OS');

  // Presence mode (no PIN/TOTP) still uses the login endpoint to establish a
  // session cookie. Gate mode is deliberately not exercised by this smoke test.
  const enter = page.getByRole('button', { name: /Enter workspace|Unlock workspace/ });
  if (await enter.isVisible().catch(() => false)) {
    await enter.click();
  }

  await expect(
    page.getByRole('heading', { name: /Good (morning|afternoon|evening)\./ }),
  ).toBeVisible();
  const primary = page.getByRole('navigation', { name: 'Primary', exact: true });
  await expect(primary).toBeVisible();

  const views = [
    ['Review', 'Review.'],
    ['Decks', 'Decks.'],
    ['Cards', 'Cards.'],
    ['Analytics', 'Analytics.'],
    ['Skills', 'Skills.'],
    ['Import', 'Import.'],
    ['MFF', 'MFF.'],
    ['Export', 'Export.'],
    ['Admin', 'Admin.'],
  ] as const;

  for (const [link, heading] of views) {
    await primary.getByRole('link', { name: link }).click();
    await expect(page.getByRole('heading', { name: heading, exact: true })).toBeVisible();
  }

  await page.goto('/#/route-that-does-not-exist');
  await expect(page.getByRole('heading', { name: 'This page slipped out of the deck.' })).toBeVisible();

  expect(pageErrors).toEqual([]);
  expect(serverErrors).toEqual([]);
});
