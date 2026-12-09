import { expect, test } from '@playwright/test';

/**
 * Design/10 §10.8 T7: the read-only "plan my day" suggestion surfaces a due
 * task and one click schedules it (`scheduled_date`). The test task is created
 * and deleted through the API so no live data is left behind.
 */
test('daily plan suggests a due task and schedules it', async ({ page }) => {
  test.setTimeout(120_000);
  const apiURL = process.env.E2E_API_URL ?? 'http://127.0.0.1:8080';
  const day = new Date().toISOString().slice(0, 10);
  const title = `E2E plan ${Date.now()}`;

  const created = await page.request.post(`${apiURL}/api/v1/plan/commitments`, {
    data: { title, due_date: day, estimate_minutes: 30, importance: 4, urgency: 4 },
  });
  expect(created.status()).toBe(201);
  const id = (await created.json()).id as number;

  try {
    await page.goto('/');
    const enter = page.getByRole('button', { name: /Enter workspace|Unlock workspace/ });
    if (await enter.isVisible().catch(() => false)) await enter.click();

    const primary = page.getByRole('navigation', { name: 'Primary', exact: true });
    await primary.getByRole('link', { name: 'Čas', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'Čas.', exact: true })).toBeVisible();

    const panel = page.locator('[aria-label="Daily plan"]');
    await panel.getByLabel('Plan day').fill(day);
    await panel.getByRole('button', { name: /Suggest/ }).click();
    const row = panel.locator('.plan-row').filter({ hasText: title });
    await expect(row).toBeVisible();
    await expect(row.getByRole('button', { name: 'Schedule', exact: true })).toBeEnabled();
    await row.getByRole('button', { name: 'Schedule', exact: true }).click();

    await expect
      .poll(async () => {
        const response = await page.request.get(`${apiURL}/api/v1/plan/commitments?limit=200`);
        const payload = (await response.json()) as {
          commitments: { id: number; scheduled_date: string | null }[];
        };
        return payload.commitments.find((item) => item.id === id)?.scheduled_date;
      })
      .toBe(day);
  } finally {
    await page.request
      .delete(`${apiURL}/api/v1/plan/commitments/${id}`)
      .catch(() => undefined);
  }
});
