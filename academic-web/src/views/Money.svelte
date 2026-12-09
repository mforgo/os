<script lang="ts">
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import MoneyTabs from '../lib/components/MoneyTabs.svelte';
  import { api, errorMessage } from '../lib/api';
  import { toDayKey } from '../lib/format';
  import {
    budgetMinor,
    formatMoney,
    majorToMinor,
    monthKey,
    monthLabel,
    spendMinor,
  } from '../lib/money';
  import type {
    MoneyAccount,
    MoneyAccountKind,
    MoneyBalance,
    MoneyCategory,
    MoneyOverview,
    MoneyNetWorth,
  } from '../lib/types';

  const today = toDayKey(new Date());
  const accountKinds = ['checking', 'savings', 'cash', 'credit', 'investment', 'other'];
  const currencies = ['CZK', 'EUR'];

  let month = $state(monthKey());
  let accounts = $state<MoneyAccount[]>([]);
  let balances = $state<MoneyBalance[]>([]);
  let categories = $state<MoneyCategory[]>([]);
  let overview = $state<MoneyOverview | null>(null);
  let netWorth = $state<MoneyNetWorth | null>(null);
  let uncategorizedCount = $state(0);
  let loading = $state(true);
  let error = $state('');
  let busy = $state<string | null>(null);
  let reloadToken = $state(0);

  let newAccountName = $state('');
  let newAccountKind = $state<MoneyAccountKind>('checking');
  let newAccountCurrency = $state('CZK');
  let newAccountOpening = $state('0');

  let newTxAccount = $state<number | null>(null);
  let newTxDescription = $state('');
  let newTxAmount = $state('');
  let newTxDate = $state(today);
  let newTxCategory = $state<number | null>(null);

  const currency = $derived(netWorth?.currency || accounts[0]?.currency || 'CZK');
  const categoryName = $derived(new Map(categories.map((category) => [category.id, category.name])));
  const budgetTotal = $derived(
    (overview?.budgets ?? []).reduce((total, row) => total + budgetMinor(row), 0),
  );
  const expense = $derived(overview?.expense_minor ?? 0);
  const budgetRatio = $derived(budgetTotal > 0 ? Math.min(100, Math.round((expense / budgetTotal) * 100)) : 0);

  function accountBalance(account: MoneyAccount): number | null {
    const reported = (netWorth?.accounts ?? []).find(
      (entry) => entry.account_id === account.id || entry.name === account.name,
    );
    if (reported) return reported.balance_minor;
    const latest = balances
      .filter((balance) => balance.account_id === account.id)
      .sort((a, b) => b.as_of_date.localeCompare(a.as_of_date))[0];
    if (latest) return latest.balance_minor;
    return account.opening_balance_minor;
  }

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
      loadPart(() => api.listMoneyAccounts(), (value) => {
        accounts = value.accounts ?? [];
        if (newTxAccount === null && accounts.length > 0) newTxAccount = accounts[0].id;
      }),
      loadPart(() => api.listMoneyBalances(), (value) => (balances = value.balances ?? [])),
      loadPart(() => api.listMoneyCategories(), (value) => (categories = value.categories ?? [])),
      loadPart(() => api.getMoneyOverview(month), (value) => (overview = value)),
      loadPart(() => api.getNetWorth(), (value) => (netWorth = value)),
      loadPart(
        () => api.listUncategorized(),
        (value) => (uncategorizedCount = (value.transactions ?? []).length),
      ),
    ]);
    loading = false;
  }

  $effect(() => {
    void reloadToken;
    void month;
    void load();
  });

  async function addAccount(): Promise<void> {
    const accountName = newAccountName.trim();
    if (!accountName) return;
    busy = 'add-account';
    error = '';
    try {
      await api.createMoneyAccount({
        name: accountName,
        kind: newAccountKind,
        currency: newAccountCurrency,
        opening_balance_minor: majorToMinor(Number(newAccountOpening) || 0),
      });
      newAccountName = '';
      newAccountOpening = '0';
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function addTransaction(): Promise<void> {
    if (newTxAccount === null || !newTxAmount.trim()) return;
    busy = 'add-transaction';
    error = '';
    try {
      await api.createMoneyTransaction({
        account_id: newTxAccount,
        posted_at: newTxDate ? `${newTxDate}T12:00:00` : undefined,
        amount_minor: majorToMinor(Number(newTxAmount)),
        description: newTxDescription.trim() || 'Bez popisu · Untitled',
        category_id: newTxCategory,
        currency: accounts.find((account) => account.id === newTxAccount)?.currency ?? 'CZK',
      });
      newTxDescription = '';
      newTxAmount = '';
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }
</script>

<PageHeader
  eyebrow="Peníze · Money"
  title="Peníze."
  lede="Accounts, budgets and recurring flows in integer minor units — displayed as CZK, never as floating-point guesses."
>
  <button class="btn btn-secondary" type="button" onclick={() => (reloadToken += 1)} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <a class="btn btn-primary" href="#/money/transactions">
    <Icon name="history" size={15} />
    Transakce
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

<section class="grid grid-4 stats" aria-label="Money at a glance">
  <div class="panel stat">
    <div class="eyebrow">Net worth · {currency}</div>
    <strong>{formatMoney(netWorth?.total_minor ?? 0, currency)}</strong>
    <span class="muted">as of {netWorth?.as_of?.slice(0, 10) ?? '—'}</span>
  </div>
  <div class="panel stat">
    <div class="eyebrow">Výdaje · {monthLabel(month)}</div>
    <strong class="expense">{formatMoney(-expense, currency)}</strong>
    <span class="muted">
      {#if budgetTotal > 0}
        z rozpočtu {formatMoney(budgetTotal, currency)} · {budgetRatio}%
      {:else}
        rozpočet nenastaven · no budget
      {/if}
    </span>
    <div class="bar-track" aria-hidden="true"><div class="bar-fill" style:width={`${budgetRatio}%`}></div></div>
  </div>
  <div class="panel stat">
    <div class="eyebrow">Příjmy · Income</div>
    <strong class="income">{formatMoney(overview?.income_minor ?? 0, currency)}</strong>
    <span class="muted">net {formatMoney(overview?.net_minor ?? 0, currency, { signDisplay: 'always' })}</span>
  </div>
  <a class="panel stat link-stat" href="#/money/transactions">
    <div class="eyebrow">Bez kategorie · Uncategorized</div>
    <strong>{uncategorizedCount}</strong>
    <span class="muted">transactions to review →</span>
  </a>
</section>

<div class="money-grid">
  <section class="panel" aria-label="Quick add">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Quick add</div>
        <h2 style="margin-top:.3rem">Nový účet · New account</h2>
      </div>
    </div>
    <div class="panel-body">
      <div class="inline-form">
        <input
          class="input"
          type="text"
          aria-label="Account name"
          placeholder="George, hotovost, Portu…"
          bind:value={newAccountName}
          onkeydown={(event) => {
            if (event.key === 'Enter') void addAccount();
          }}
        />
        <select class="select narrow" aria-label="Account kind" bind:value={newAccountKind}>
          {#each accountKinds as kind (kind)}<option value={kind}>{kind}</option>{/each}
        </select>
      </div>
      <div class="inline-form">
        <select class="select narrow" aria-label="Account currency" bind:value={newAccountCurrency}>
          {#each currencies as code (code)}<option value={code}>{code}</option>{/each}
        </select>
        <input
          class="input amount"
          type="number"
          step="0.01"
          aria-label="Opening balance in major units"
          bind:value={newAccountOpening}
        />
        <button class="btn btn-primary btn-sm" type="button" disabled={busy === 'add-account' || !newAccountName.trim()} onclick={addAccount}>
          Add
        </button>
      </div>
      <p class="hint">Počáteční zůstatek se ukládá jako celé haléře · opening balance is stored in minor units.</p>

      <div class="divider"></div>

      <div class="eyebrow">Rychlý záznam · Transaction</div>
      <div class="inline-form tx-form">
        <input
          class="input"
          type="text"
          aria-label="Transaction description"
          placeholder="Co to bylo? · Description…"
          bind:value={newTxDescription}
          onkeydown={(event) => {
            if (event.key === 'Enter') void addTransaction();
          }}
        />
        <input
          class="input amount"
          type="number"
          step="0.01"
          aria-label="Amount in major units"
          placeholder="−1234.56"
          bind:value={newTxAmount}
        />
      </div>
      <div class="inline-form">
        <select class="select" aria-label="Account" bind:value={newTxAccount}>
          {#each accounts as account (account.id)}<option value={account.id}>{account.name}</option>{/each}
        </select>
        <select class="select" aria-label="Category" bind:value={newTxCategory}>
          <option value={null}>Bez kategorie</option>
          {#each categories as category (category.id)}<option value={category.id}>{category.name}</option>{/each}
        </select>
        <input class="input date" type="date" aria-label="Posted date" bind:value={newTxDate} />
      </div>
      <div class="inline-form">
        <button class="btn btn-primary btn-sm" type="button" disabled={busy === 'add-transaction' || !newTxAmount.trim() || newTxAccount === null} onclick={addTransaction}>
          <Icon name="plus" size={14} />
          Přidat transakci
        </button>
        <span class="hint">Záporná částka = výdaj · negative = expense</span>
      </div>
    </div>
  </section>

  <section class="panel" aria-label="Accounts">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Účty · Accounts</div>
        <h2 style="margin-top:.3rem">Where the money lives</h2>
      </div>
      <span class="badge">{accounts.length}</span>
    </div>
    <div class="panel-body tight">
      {#if loading}
        <div class="skeleton" style="height:10rem"></div>
      {:else if accounts.length === 0}
        <p class="muted" style="padding:1rem 0">No accounts yet. Add one on the left.</p>
      {:else}
        {#each accounts as account (account.id)}
          <div class="account-row">
            <Icon name={account.kind === 'investment' ? 'chart' : account.kind === 'cash' ? 'archive' : 'calculator'} size={15} />
            <div class="account-copy">
              <strong>{account.name}</strong>
              <span class="muted">
                {account.kind}{account.institution ? ` · ${account.institution}` : ''} · {account.currency}
              </span>
            </div>
            <span class="mono balance">{formatMoney(accountBalance(account), account.currency)}</span>
          </div>
        {/each}
      {/if}
      <p class="hint">Balance = opening + transactions, or the latest snapshot for investment accounts.</p>
    </div>
  </section>
</div>

<section class="panel" aria-label="Spend by category">
  <div class="panel-header">
    <div>
      <div class="eyebrow">Kategorie · {monthLabel(month)}</div>
      <h2 style="margin-top:.3rem">Spend by category</h2>
    </div>
    <input class="input month-input" type="month" aria-label="Overview month" bind:value={month} />
  </div>
  <div class="panel-body">
    {#if (overview?.by_category ?? []).length === 0}
      <p class="muted" style="padding:1rem 0">No categorized spend this month.</p>
    {:else}
      <div class="category-rows">
        {#each overview?.by_category ?? [] as row, index (row.category_id ?? index)}
          {@const spent = spendMinor(row)}
          <div class="category-row">
            <div class="category-head">
              <strong>{row.name ?? row.category_name ?? (row.category_id ? categoryName.get(row.category_id) : null) ?? 'Ostatní · Other'}</strong>
              <span class="mono">{formatMoney(Math.abs(spent), currency)}</span>
            </div>
            <div class="bar-track">
              <div class="bar-fill" style:width={`${Math.min(100, Math.round((Math.abs(spent) / Math.max(1, Math.abs(expense))) * 100))}%`}></div>
            </div>
          </div>
        {/each}
      </div>
    {/if}
  </div>
</section>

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

  .stat strong.expense {
    color: rgb(var(--rose));
  }

  .stat strong.income {
    color: rgb(var(--sage));
  }

  .stat .muted {
    font-size: 0.66rem;
  }

  .link-stat:hover {
    border-color: rgb(var(--accent));
  }

  .bar-track {
    height: 0.4rem;
    margin-top: 0.4rem;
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

  .money-grid {
    display: grid;
    grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr);
    gap: 1rem;
    align-items: start;
    margin-bottom: 1rem;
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
    width: 7.5rem;
  }

  .inline-form .amount {
    width: 8rem;
  }

  .inline-form .date {
    width: 10rem;
  }

  .hint {
    color: rgb(var(--muted));
    font-size: 0.66rem;
  }

  .divider {
    margin: 1rem 0;
    border-top: 1px solid rgb(var(--line) / 0.6);
  }

  .account-row {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    padding: 0.6rem 0.1rem;
    border-bottom: 1px solid rgb(var(--line) / 0.55);
  }

  .account-row:last-of-type {
    border-bottom: 0;
  }

  .account-copy {
    display: flex;
    flex: 1;
    flex-direction: column;
    min-width: 0;
    line-height: 1.3;
  }

  .account-copy strong {
    overflow: hidden;
    font-size: 0.78rem;
    font-weight: 550;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .account-copy .muted {
    font-size: 0.62rem;
  }

  .account-row .balance {
    font-size: 0.75rem;
    white-space: nowrap;
  }

  .category-rows {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
  }

  .category-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.6rem;
    font-size: 0.75rem;
  }

  .category-head .mono {
    color: rgb(var(--muted));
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
