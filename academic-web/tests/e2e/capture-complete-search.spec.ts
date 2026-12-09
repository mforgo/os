import { expect, test } from '@playwright/test';

/**
 * Design/10 §10.25 acceptance: a Playwright smoke for capture → complete →
 * search. Runs against the live API (E2E_API_URL) in presence mode; the one
 * captured commitment is deleted in `finally` so no test data is left behind.
 */
test('capture a task, complete it, then find it via search', async ({ page }) => {
  test.setTimeout(120_000);
  const apiURL = process.env.E2E_API_URL ?? 'http://127.0.0.1:8080';
  const title = `E2E smoke ${Date.now()}`;
  let createdId: number | null = null;

  try {
    await page.goto('/');
    const enter = page.getByRole('button', { name: /Enter workspace|Unlock workspace/ });
    if (await enter.isVisible().catch(() => false)) await enter.click();

    const primary = page.getByRole('navigation', { name: 'Primary', exact: true });
    await primary.getByRole('link', { name: 'Plán', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'Plán.', exact: true })).toBeVisible();

    // Capture through the UI; intercept the POST to learn the new id.
    const [createResp] = await Promise.all([
      page.waitForResponse(
        (r) => r.url().includes('/api/v1/plan/commitments') && r.request().method() === 'POST',
      ),
      (async () => {
        await page.getByRole('textbox', { name: 'Quick capture' }).fill(title);
        await page.getByRole('button', { name: 'Capture', exact: true }).click();
      })(),
    ]);
    expect(createResp.status()).toBe(201);
    createdId = (await createResp.json()).id as number;
    expect(createdId).toBeGreaterThan(0);
    await expect(page.getByText(title, { exact: true }).first()).toBeVisible();

    // Capture lands in Inbox. Triage it, then complete it from the task list.
    const triageRow = page.locator('.triage-row').filter({ hasText: title });
    await expect(triageRow).toBeVisible();
    await triageRow.getByRole('button', { name: 'Do', exact: true }).click();
    await page.getByRole('button', { name: 'Úkoly · Tasks', exact: true }).click();

    const [completeResp] = await Promise.all([
      page.waitForResponse((r) =>
        r.url().includes(`/api/v1/plan/commitments/${createdId}/complete`) &&
        r.request().method() === 'POST',
      ),
      page.getByRole('button', { name: `Complete ${title}`, exact: true }).click(),
    ]);
    expect(completeResp.status()).toBe(200);

    // Done tasks leave the open quadrants and move under Completed.
    await expect(
      page.getByRole('button', { name: `Complete ${title}`, exact: true }),
    ).toHaveCount(0);
    await page.getByRole('button', { name: /^Show \(\d+\)$/ }).click();
    await expect(page.locator('.completed-row').filter({ hasText: title })).toBeVisible();

    // Verify completion via the API.
    const listed = await page.request.get(`${apiURL}/api/v1/plan/commitments?limit=200`);
    expect(listed.status()).toBe(200);
    const row = (await listed.json()).commitments.find(
      (c: { id: number }) => c.id === createdId,
    ) as { id: number; status: string } | undefined;
    expect(row?.status).toBe('done');

    // Search finds the captured title (indexed on create, diacritic-insensitive).
    await primary.getByRole('link', { name: 'Hledání · Search', exact: true }).click();
    await expect(
      page.getByRole('heading', { name: 'Hledání · Search.', exact: true }),
    ).toBeVisible();
    const [searchResp] = await Promise.all([
      page.waitForResponse((r) =>
        r.url().includes('/api/v1/system/search') && r.request().method() === 'GET',
      ),
      (async () => {
        await page.getByRole('textbox', { name: 'Search everything' }).fill(title);
        await page.getByRole('textbox', { name: 'Search everything' }).press('Enter');
      })(),
    ]);
    expect(searchResp.status()).toBe(200);
    const payload = (await searchResp.json()) as {
      query: string;
      results: { entity_type: string; title: string }[];
    };
    expect(payload.results.some((r) => r.entity_type === 'commitment' && r.title === title)).toBe(
      true,
    );
    await expect(page.getByText(title, { exact: true }).first()).toBeVisible();
  } finally {
    if (createdId !== null) {
      await page.request
        .delete(`${apiURL}/api/v1/plan/commitments/${createdId}`)
        .catch(() => undefined);
    }
  }
});
