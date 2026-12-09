import { expect, test } from '@playwright/test';

test('opens the workspace and navigates every primary view', async ({ page }) => {
  test.setTimeout(180_000); // 30 views × API loads over the proxy.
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

  // Every nav item from src/lib/router.svelte.ts with its PageHeader title.
  // `exact: true` keeps "Review" distinct from "Týdenní review · Weekly".
  const views = [
    ['Týdenní review · Weekly', 'Týdenní review.'],
    ['Plán', 'Plán.'],
    ['Čas', 'Čas.'],
    ['Kalendář', 'Kalendář.'],
    ['Peníze', 'Peníze.'],
    ['Tělo · Body', 'Tělo.'],
    ['Měření', 'Měření.'],
    ['Tréninky', 'Tréninky.'],
    ['Výživa', 'Výživa.'],
    ['Mysl · Mind', 'Mysl.'],
    ['Deník · Journal', 'Deník.'],
    ['Čtení · Reading', 'Čtení.'],
    ['Učení · Learning', 'Učení.'],
    ['Život · Life', 'Život.'],
    ['Kontakty · Contacts', 'Kontakty.'],
    ['Doklady · Documents', 'Doklady.'],
    ['Majetek · Inventory', 'Majetek.'],
    ['Údržba · Maintenance', 'Údržba.'],
    ['Studium', 'Study.'],
    ['Review', 'Review.'],
    ['Decks', 'Decks.'],
    ['Cards', 'Cards.'],
    ['Skills', 'Skills.'],
    ['Analytics', 'Analytics.'],
    ['MFF', 'MFF.'],
    ['Import', 'Import.'],
    ['Export', 'Export.'],
    ['Integrace · Sources', 'Integrace · Sources.'],
    ['Hledání · Search', 'Hledání · Search.'],
    ['Admin', 'Admin.'],
  ] as const;

  for (const [link, heading] of views) {
    await primary.getByRole('link', { name: link, exact: true }).click();
    await expect(page.getByRole('heading', { name: heading, exact: true })).toBeVisible();
  }

  await page.goto('/#/route-that-does-not-exist');
  await expect(page.getByRole('heading', { name: 'This page slipped out of the deck.' })).toBeVisible();

  expect(pageErrors).toEqual([]);
  expect(serverErrors).toEqual([]);
});
