import { expect, test } from '@playwright/test';

test('opens items for editing on click', async ({ page }) => {
  test.setTimeout(120_000);
  const apiURL = process.env.E2E_API_URL ?? 'http://127.0.0.1:8080';
  const title = `E2E open ${Date.now()}`;
  let commitmentId: number | null = null;
  let goalId: number | null = null;
  let projectId: number | null = null;

  const created = await page.request.post(`${apiURL}/api/v1/plan/commitments`, {
    data: { title, status: 'todo', importance: 3, urgency: 2 },
  });
  expect(created.status()).toBe(201);
  commitmentId = (await created.json()).id as number;

  const goal = await page.request.post(`${apiURL}/api/v1/plan/goals`, { data: { title: `${title} goal` } });
  expect(goal.status()).toBe(201);
  goalId = (await goal.json()).id as number;

  const project = await page.request.post(`${apiURL}/api/v1/plan/projects`, {
    data: { title: `${title} project` },
  });
  expect(project.status()).toBe(201);
  projectId = (await project.json()).id as number;

  try {
    await page.goto('/');
    const enter = page.getByRole('button', { name: /Enter workspace|Unlock workspace/ });
    if (await enter.isVisible().catch(() => false)) await enter.click();

    const primary = page.getByRole('navigation', { name: 'Primary', exact: true });
    await primary.getByRole('link', { name: 'Plán', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'Plán.', exact: true })).toBeVisible();

    await page.locator('.task-row').filter({ hasText: title }).first().click();
    const taskDialog = page.getByRole('dialog', { name: 'Edit task' });
    await expect(taskDialog).toBeVisible();
    await taskDialog.getByLabel('Title').fill(`${title} edited`);
    await taskDialog.getByRole('button', { name: 'Save changes', exact: true }).click();
    await expect(taskDialog).toBeHidden();

    await page.getByRole('button', { name: 'Cíle', exact: true }).click();
    await page.locator('.task-row').filter({ hasText: `${title} goal` }).first().click();
    const goalDialog = page.getByRole('dialog', { name: 'Edit goal' });
    await expect(goalDialog).toBeVisible();
    await goalDialog.getByLabel('Status').selectOption('done');
    await goalDialog.getByRole('button', { name: 'Save changes', exact: true }).click();
    await expect(goalDialog).toBeHidden();

    await page.getByRole('button', { name: 'Projekty', exact: true }).click();
    await page.locator('.task-row').filter({ hasText: `${title} project` }).first().click();
    const projectDialog = page.getByRole('dialog', { name: 'Edit project' });
    await expect(projectDialog).toBeVisible();
    await projectDialog.getByLabel('Status').selectOption('active');
    await projectDialog.getByRole('button', { name: 'Save changes', exact: true }).click();
    await expect(projectDialog).toBeHidden();

    await expect
      .poll(async () => {
        const response = await page.request.get(`${apiURL}/api/v1/plan/commitments?limit=200`);
        const payload = (await response.json()) as { commitments: { id: number; title: string }[] };
        return payload.commitments.find((entry) => entry.id === commitmentId)?.title ?? null;
      })
      .toBe(`${title} edited`);
  } finally {
    if (commitmentId !== null) await page.request.delete(`${apiURL}/api/v1/plan/commitments/${commitmentId}`).catch(() => undefined);
    if (goalId !== null) await page.request.delete(`${apiURL}/api/v1/plan/goals/${goalId}`).catch(() => undefined);
    if (projectId !== null) await page.request.delete(`${apiURL}/api/v1/plan/projects/${projectId}`).catch(() => undefined);
  }
});
