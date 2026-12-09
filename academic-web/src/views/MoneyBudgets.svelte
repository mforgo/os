<script lang="ts">
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import MoneyTabs from '../lib/components/MoneyTabs.svelte';
  import { api, errorMessage } from '../lib/api';
  import {
    formatMoney,
    majorToMinor,
    monthKey,
    monthLabel,
    spendMinor,
  } from '../lib/money';
  import type { MoneyBudget, MoneyCategory, MoneyOverview } from '../lib/types';

  let month = $state(monthKey());
  let budgets = $state<MoneyBudget[]>([]);
  let categories = $state<MoneyCategory[]>([]);
  let overview = $state<MoneyOverview | null>(null);
  let loading = $state(true);
  let error = $state('');
  let busy = $state<string | null>(null);
  let reloadToken = $state(0);

  let newCategoryId = $state<number | null>(null);
  let newAmount = $state('');
  let newRollover = $state(false);
  let newCategoryName = $state('');
  let newCategoryKind = $state('expense');

  const currency = 'CZK';
  const categoryName = $derived(new Map(categories.map((category) => [category.id, category.name])));
  const statusByCategory = $derived(
    new Map(
      (overview?.budgets ?? [])
        .filter((row) => row.category_id !== null)
        .map((row) => [row.category_id, row]),
    ),
  );
  const totalLimit = $derived(budgets.reduce((sum, budget) => sum + budget.amount_minor, 0));
  const totalSpent = $derived(
    budgets.reduce((sum, budget) => sum + spendMinor(statusByCategory.get(budget.category_id) ?? {}), 0),
  );
  const totalRatio = $derived(
    totalLimit > 0 ? Math.min(100, Math.round((totalSpent / totalLimit) * 100)) : 0,
  );

  async function loadPart<T>(request: () => Promise<T>, apply: (value: T) => void): Promise<void> {
    try {
      apply(await request());
    } catch (failure) {
      error = errorMessage(failure);
    }
  }

  async function load(): Promise<void> {
    loading = true;
    error = '';
    await Promise.all([
      loadPart(() => api.listMoneyBudgets(), (value) => {
        budgets = value.budgets ?? [];
        if (newCategoryId === null && categories.length === 0 && budgets.length > 0) {
          newCategoryId = budgets[0].category_id;
        }
      }),
      loadPart(() => api.listMoneyCategories(), (value) => {
        categories = value.categories ?? [];
        if (newCategoryId === null && categories.length > 0) newCategoryId = categories[0].id;
      }),
      loadPart(() => api.getMoneyOverview(month), (value) => (overview = value)),
    ]);
    loading = false;
  }

  $effect(() => {
    void reloadToken;
    void month;
    void load();
  });

  async function saveBudget(): Promise<void> {
    if (newCategoryId === null || !newAmount.trim()) return;
    busy = 'save-budget';
    error = '';
    try {
      await api.upsertMoneyBudget({
        category_id: newCategoryId,
        period: month,
        amount_minor: majorToMinor(Number(newAmount)),
        currency,
        rollover: newRollover,
      });
      newAmount = '';
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function addCategory(): Promise<void> {
    const categoryNameValue = newCategoryName.trim();
    if (!categoryNameValue) return;
    busy = 'add-category';
    error = '';
    try {
      const created = await api.createMoneyCategory({ name: categoryNameValue, kind: newCategoryKind });
      newCategoryName = '';
      newCategoryId = created.id;
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  function spentFor(budget: MoneyBudget): number {
    const status = statusByCategory.get(budget.category_id);
    if (status) return spendMinor(status);
    const row = (overview?.by_category ?? []).find((entry) => entry.category_id === budget.category_id);
    return row ? spendMinor(row) : 0;
  }
</script>

<PageHeader
  eyebrow="Peníze · Money"
  title="Rozpočty."
  lede="Monthly per-category limits. Spend is computed by the server from categorized transactions — budgets are just the guard rails."
>
  <button class="btn btn-secondary" type="button" onclick={() => (reloadToken += 1)} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <a class="btn btn-primary" href="#/money/insights">
    <Icon name="spark" size={15} />
    Insights
  </a>
</PageHeader>

<MoneyTabs />

{#if error}
  <div class="alert alert-error" role="alert" style="margin-bottom:1rem">
    <Icon name="alert" size={17} />
    <span>{error}</span>
    <button class="btn btn-sm btn-ghost" style="margin-left:auto" type="button" onclick={() => (reloadToken += 1)}>
      Retry
    </button>
  </div>
{/if}

<section class="grid grid-3 stats" aria-label="Budget totals">
  <div class="panel stat">
    <div class="eyebrow">Limit · {monthLabel(month)}</div>
    <strong>{formatMoney(totalLimit, currency)}</strong>
    <span class="muted">{budgets.length} budget rows</span>
  </div>
  <div class="panel stat">
    <div class="eyebrow">Utraceno · Spent</div>
    <strong class="spent">{formatMoney(totalSpent, currency)}</strong>
    <span class="muted">{totalRatio}% limitu · of limit</span>
    <div class="bar-track" aria-hidden="true"><div class="bar-fill over" class:alert={totalRatio > 100} style:width={`${Math.min(100, totalRatio)}%`}></div></div>
  </div>
  <div class="panel stat">
    <div class="eyebrow">Celkem · Overview</div>
    <strong>{formatMoney(overview?.expense_minor ?? 0, currency)}</strong>
    <span class="muted">expenses in {month}</span>
  </div>
</section>

<div class="money-grid">
  <section class="panel" aria-label="Budget list">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Limits</div>
        <h2 style="margin-top:.3rem">Rozpočty · Budgets</h2>
      </div>
      <input class="input month-input" type="month" aria-label="Budget month" bind:value={month} />
    </div>
    <div class="panel-body tight">
      {#if loading}
        <div class="skeleton" style="height:12rem"></div>
      {:else if budgets.length === 0}
        <p class="muted" style="padding:1rem 0">No budgets yet. Set one on the right.</p>
      {:else}
        {#each budgets as budget (budget.id)}
          {@const spent = spentFor(budget)}
          {@const ratio = budget.amount_minor > 0 ? Math.round((spent / budget.amount_minor) * 100) : 0}
          <div class="budget-row">
            <div class="budget-head">
              <div class="budget-copy">
                <strong>{categoryName.get(budget.category_id) ?? `Kategorie ${budget.category_id}`}</strong>
                <span class="muted mono">{budget.period}{budget.rollover ? ' · rollover' : ''}</span>
              </div>
              <span class="mono budget-amount">
                {formatMoney(spent, budget.currency || currency)} / {formatMoney(budget.amount_minor, budget.currency || currency)}
              </span>
            </div>
            <div class="bar-track">
              <div class="bar-fill" class:over={ratio > 100} style:width={`${Math.min(100, ratio)}%`}></div>
            </div>
            <div class="muted ratio">{ratio}% · {formatMoney(budget.amount_minor - spent, budget.currency || currency)} left</div>
          </div>
        {/each}
      {/if}
    </div>
  </section>

  <section class="panel" aria-label="Upsert budget">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Upsert one</div>
        <h2 style="margin-top:.3rem">Nový limit · New budget</h2>
      </div>
    </div>
    <div class="panel-body">
      <div class="inline-form">
        <select class="select" aria-label="Category" bind:value={newCategoryId}>
          <option value={null}>Vyber kategorii…</option>
          {#each categories.filter((category) => category.kind !== 'income') as category (category.id)}
            <option value={category.id}>{category.name}</option>
          {/each}
        </select>
        <input class="input amount" type="number" step="0.01" aria-label="Monthly limit" placeholder="5000.00" bind:value={newAmount} />
      </div>
      <div class="inline-form">
        <label class="check"><input type="checkbox" bind:checked={newRollover} /> rollover</label>
        <button class="btn btn-primary btn-sm" type="button" disabled={busy === 'save-budget' || newCategoryId === null || !newAmount.trim()} onclick={saveBudget}>
          <Icon name="check" size={14} />
          Save budget
        </button>
      </div>
      <p class="hint">PUT /money/budgets upserts one {month} limit — the amount is sent in haléře (minor units).</p>

      <div class="divider"></div>

      <div class="eyebrow">Kategorie · Categories</div>
      <div class="inline-form">
        <input
          class="input"
          type="text"
          aria-label="New category name"
          placeholder="Jídlo, doprava, nájem…"
          bind:value={newCategoryName}
          onkeydown={(event) => {
            if (event.key === 'Enter') void addCategory();
          }}
        />
        <select class="select narrow" aria-label="Category kind" bind:value={newCategoryKind}>
          <option value="expense">expense</option>
          <option value="income">income</option>
          <option value="transfer">transfer</option>
        </select>
        <button class="btn btn-secondary btn-sm" type="button" disabled={busy === 'add-category' || !newCategoryName.trim()} onclick={addCategory}>
          Add
        </button>
      </div>
    </div>
  </section>
</div>

<style>
  .stats {
    margin-bottom: 1rem;
  }

  .stat {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    padding: 1rem 1.1rem;
  }

  .stat strong {
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1.75rem;
    font-weight: 500;
    line-height: 1.15;
  }

  .stat strong.spent {
    color: rgb(var(--rose));
  }

  .stat .muted {
    font-size: 0.66rem;
  }

  .money-grid {
    display: grid;
    grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr);
    gap: 1rem;
    align-items: start;
  }

  .budget-row {
    padding: 0.7rem 0.1rem;
    border-bottom: 1px solid rgb(var(--line) / 0.55);
  }

  .budget-row:last-child {
    border-bottom: 0;
  }

  .budget-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.6rem;
  }

  .budget-copy {
    display: flex;
    flex-direction: column;
    line-height: 1.3;
  }

  .budget-copy strong {
    font-size: 0.78rem;
    font-weight: 550;
  }

  .budget-copy .muted {
    font-size: 0.62rem;
  }

  .budget-amount {
    font-size: 0.7rem;
    white-space: nowrap;
  }

  .bar-track {
    height: 0.4rem;
    margin: 0.4rem 0 0.2rem;
    overflow: hidden;
    border-radius: 99px;
    background: rgb(var(--line) / 0.5);
  }

  .bar-fill {
    height: 100%;
    min-width: 2px;
    border-radius: inherit;
    background: rgb(var(--sage) / 0.7);
  }

  .bar-fill.over,
  .bar-fill.alert {
    background: rgb(var(--rose) / 0.75);
  }

  .ratio {
    font-size: 0.64rem;
  }

  .inline-form {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    margin-bottom: 0.55rem;
  }

  .inline-form .input:first-child,
  .inline-form .select:not(.narrow) {
    flex: 1;
    min-width: 0;
  }

  .inline-form .narrow {
    width: 7rem;
  }

  .inline-form .amount {
    width: 8rem;
  }

  .check {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    color: rgb(var(--muted));
    font-size: 0.72rem;
  }

  .hint {
    color: rgb(var(--muted));
    font-size: 0.66rem;
  }

  .divider {
    margin: 1rem 0;
    border-top: 1px solid rgb(var(--line) / 0.6);
  }

  .month-input {
    width: auto;
    min-height: 2.2rem;
    padding: 0.35rem 0.5rem;
    font-size: 0.74rem;
  }

  @media (max-width: 1000px) {
    .money-grid {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
