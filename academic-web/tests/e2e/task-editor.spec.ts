import { expect, test } from '@playwright/test';

/**
 * The task editor must make the derived quadrant explicit at creation time and
 * let the user change type, status, priority and dates afterwards. The test task
 * is removed through the API in `finally`.
 */
test('creates a task with an explicit priority and edits it', async ({ page }) => {
  test.setTimeout(120_000);
  const apiURL = process.env.E2E_API_URL ?? 'http://127.0.0.1:8080';
  const title = `E2E editor ${Date.now()}`;
  let createdId: number | null = null;

  try {
    await page.goto('/');
    const enter = page.getByRole('button', { name: /Enter workspace|Unlock workspace/ });
    if (await enter.isVisible().catch(() => false)) await enter.click();

    const primary = page.getByRole('navigation', { name: 'Primary', exact: true });
    await primary.getByRole('link', { name: 'Plán', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'Plán.', exact: true })).toBeVisible();

    await page.getByRole('button', { name: 'Details', exact: true }).click();
    const createDialog = page.getByRole('dialog', { name: 'New task' });
    await createDialog.getByLabel('Title').fill(title);
    await createDialog.getByLabel('Type').selectOption('errand');
    await createDialog.getByLabel('Status').selectOption('doing');
    await createDialog.getByLabel(/Due date/).fill('2026-12-20');
    await createDialog.getByRole('button', { name: /Delegovat · Delegate/ }).click();
    await createDialog.getByRole('button', { name: 'Create task', exact: true }).click();

    await expect(page.getByText(title, { exact: true }).first()).toBeVisible();

    const listed = await page.request.get(`${apiURL}/api/v1/plan/commitments?limit=200`);
    expect(listed.status()).toBe(200);
    const data = (await listed.json()) as {
      commitments: {
        id: number;
        title: string;
        kind: string;
        status: string;
        quadrant: string;
        due_date: string | null;
      }[];
    };
    const created = data.commitments.find((item) => item.title === title);
    expect(created).toMatchObject({
      kind: 'errand',
      status: 'doing',
      quadrant: 'delegate',
      due_date: '2026-12-20',
    });
    createdId = created?.id ?? null;

    await page.getByRole('button', { name: `Edit ${title}`, exact: true }).click();
    const editDialog = page.getByRole('dialog', { name: 'Edit task' });
    await editDialog.getByLabel('Status').selectOption('waiting');
    await editDialog.getByRole('button', { name: /Dělat · Do/ }).click();
    await editDialog.getByRole('button', { name: 'Save changes', exact: true }).click();

    await expect
      .poll(async () => {
        if (createdId === null) return null;
        const response = await page.request.get(`${apiURL}/api/v1/plan/commitments?limit=200`);
        const payload = (await response.json()) as {
          commitments: { id: number; status: string; quadrant: string }[];
        };
        const item = payload.commitments.find((entry) => entry.id === createdId);
        return item ? `${item.status}:${item.quadrant}` : null;
      })
      .toBe('waiting:do');
  } finally {
    if (createdId !== null) {
      await page.request
        .delete(`${apiURL}/api/v1/plan/commitments/${createdId}`)
        .catch(() => undefined);
    }
  }
});
