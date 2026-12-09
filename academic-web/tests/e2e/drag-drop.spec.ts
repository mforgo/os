import { expect, test } from '@playwright/test';

/**
 * Drag and drop must move a task between Eisenhower sections (adjusting the
 * priority preset) and between Board status columns (adjusting the status).
 * The test task is created and deleted through the API.
 */
test('drags a task between priority sections and board columns', async ({ page }) => {
  test.setTimeout(120_000);
  const apiURL = process.env.E2E_API_URL ?? 'http://127.0.0.1:8080';
  const title = `E2E drag ${Date.now()}`;
  let createdId: number | null = null;

  const created = await page.request.post(`${apiURL}/api/v1/plan/commitments`, {
    data: { title, status: 'todo', importance: 3, urgency: 2 },
  });
  expect(created.status()).toBe(201);
  createdId = (await created.json()).id as number;

  try {
    await page.goto('/');
    const enter = page.getByRole('button', { name: /Enter workspace|Unlock workspace/ });
    if (await enter.isVisible().catch(() => false)) await enter.click();

    const primary = page.getByRole('navigation', { name: 'Primary', exact: true });
    await primary.getByRole('link', { name: 'Plán', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'Plán.', exact: true })).toBeVisible();

    // Schedule → Do changes importance/urgency to the Do preset (4 × 3).
    const row = page.locator('.quadrant .task-row').filter({ hasText: title });
    await expect(row).toBeVisible();
    await row.dragTo(page.getByRole('region', { name: 'Dělat · Do section' }));

    await expect
      .poll(async () => {
        if (createdId === null) return null;
        const response = await page.request.get(`${apiURL}/api/v1/plan/commitments?limit=200`);
        const payload = (await response.json()) as {
          commitments: { id: number; quadrant: string; importance: number; urgency: number }[];
        };
        const item = payload.commitments.find((entry) => entry.id === createdId);
        return item ? `${item.quadrant}:${item.importance}x${item.urgency}` : null;
      })
      .toBe('do:4x3');

    // Board columns change the status: To do → In progress.
    await page.getByRole('button', { name: 'Board', exact: true }).click();
    const card = page.locator('.board-card').filter({ hasText: title });
    await expect(card).toBeVisible();
    await card.dragTo(page.getByRole('region', { name: 'In progress column' }));

    await expect
      .poll(async () => {
        if (createdId === null) return null;
        const response = await page.request.get(`${apiURL}/api/v1/plan/commitments?limit=200`);
        const payload = (await response.json()) as {
          commitments: { id: number; status: string }[];
        };
        const item = payload.commitments.find((entry) => entry.id === createdId);
        return item?.status ?? null;
      })
      .toBe('doing');
  } finally {
    if (createdId !== null) {
      await page.request
        .delete(`${apiURL}/api/v1/plan/commitments/${createdId}`)
        .catch(() => undefined);
    }
  }
});
