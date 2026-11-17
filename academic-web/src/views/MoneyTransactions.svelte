<script lang="ts">
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import MoneyTabs from '../lib/components/MoneyTabs.svelte';
  import { api, errorMessage } from '../lib/api';
  import { formatDate, toDayKey } from '../lib/format';
  import { formatMoney, majorToMinor, monthKey, monthRange } from '../lib/money';
  import type { MoneyAccount, MoneyCategory, MoneyImportBatch, MoneyTransaction } from '../lib/types';

  let month = $state(monthKey());
  let from = $state(monthRange(monthKey()).from);
  let to = $state(monthRange(monthKey()).to);
  let accountFilter = $state('');
  let categoryFilter = $state('');
  let search = $state('');
  let query = $state('');
  let limit = $state(100);

  let transactions = $state<MoneyTransaction[]>([]);
  let uncategorized = $state<MoneyTransaction[]>([]);
  let accounts = $state<MoneyAccount[]>([]);
  let categories = $state<MoneyCategory[]>([]);
  let loading = $state(true);
  let error = $state('');
  let busy = $state<string | null>(null);
  let reloadToken = $state(0);

  let newAccount = $state<number | null>(null);
  let newDescription = $state('');
  let newAmount = $state('');
  let newDate = $state(toDayKey(new Date()));
  let newCategory = $state<number | null>(null);

  let importFilename = $state('vypis.csv');
  let importCsv = $state('');
  let batch = $state<MoneyImportBatch | null>(null);

  const accountName = $derived(new Map(accounts.map((account) => [account.id, account.name])));
  const currency = $derived(accounts[0]?.currency ?? 'CZK');

  function txAmount(tx: MoneyTransaction): string {
    return formatMoney(tx.amount_minor, tx.currency || currency, { signDisplay: 'always' });
  }

  function setMonth(value: string): void {
    month = value;
    if (value) {
      const bounds = monthRange(value);
      from = bounds.from;
      to = bounds.to;
    }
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
      loadPart(
        () =>
          api.listMoneyTransactions({
            from,
            to,
            account: accountFilter ? Number(accountFilter) : undefined,
            category: categoryFilter ? Number(categoryFilter) : undefined,
            q: query.trim() || undefined,
            limit,
          }),
        (value) => (transactions = value.transactions ?? []),
      ),
      loadPart(
        () => api.listUncategorized(),
        (value) => (uncategorized = value.transactions ?? []),
      ),
      loadPart(() => api.listMoneyAccounts(), (value) => {
        accounts = value.accounts ?? [];
        if (newAccount === null && accounts.length > 0) newAccount = accounts[0].id;
      }),
      loadPart(() => api.listMoneyCategories(), (value) => (categories = value.categories ?? [])),
    ]);
    loading = false;
  }

  $effect(() => {
    void reloadToken;
    void from;
    void to;
    void accountFilter;
    void categoryFilter;
    void query;
    void limit;
    void load();
  });

  async function addTransaction(): Promise<void> {
    if (newAccount === null || !newAmount.trim()) return;
    busy = 'add-transaction';
    error = '';
    try {
      await api.createMoneyTransaction({
        account_id: newAccount,
        posted_at: newDate ? `${newDate}T12:00:00` : undefined,
        amount_minor: majorToMinor(Number(newAmount)),
        description: newDescription.trim() || 'Bez popisu · Untitled',
        category_id: newCategory,
        currency: accounts.find((account) => account.id === newAccount)?.currency ?? 'CZK',
      });
      newDescription = '';
      newAmount = '';
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function setCategory(tx: MoneyTransaction, value: string): Promise<void> {
    busy = `category-${tx.id}`;
    error = '';
    try {
      await api.updateMoneyTransaction(tx.id, { category_id: value ? Number(value) : null });
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function remove(tx: MoneyTransaction): Promise<void> {
    busy = `delete-${tx.id}`;
    error = '';
    try {
      await api.deleteMoneyTransaction(tx.id);
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function runImport(): Promise<void> {
    if (!importCsv.trim() || !importFilename.trim()) return;
    busy = 'import';
    error = '';
    try {
      batch = await api.importMoneyCsv({
        filename: importFilename.trim(),
        csv: importCsv,
        account_id: newAccount ?? undefined,
      });
      importCsv = '';
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function refreshBatch(): Promise<void> {
    if (!batch) return;
    busy = 'batch';
    error = '';
    try {
      batch = await api.getMoneyImport(batch.id);
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }
</script>

<PageHeader
  eyebrow="Peníze · Money"
  title="Transakce."
  lede="Every amount in the API is an integer count of minor units. Filter, categorize, import CSV — the ledger stays exact."
>
  <button class="btn btn-secondary" type="button" onclick={() => (reloadToken += 1)} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <a class="btn btn-primary" href="#/money/budgets">
    <Icon name="chart" size={15} />
    Rozpočty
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

<section class="panel" aria-label="Filters">
  <div class="panel-body filters">
    <input class="input month" type="month" aria-label="Month" value={month} onchange={(event) => setMonth(event.currentTarget.value)} />
    <input class="input" type="date" aria-label="From" bind:value={from} />
    <span class="muted">–</span>
    <input class="input" type="date" aria-label="To" bind:value={to} />
    <select class="select" aria-label="Account filter" bind:value={accountFilter}>
      <option value="">Všechny účty · All accounts</option>
      {#each accounts as account (account.id)}<option value={account.id}>{account.name}</option>{/each}
    </select>
    <select class="select" aria-label="Category filter" bind:value={categoryFilter}>
      <option value="">Všechny kategorie · All</option>
      {#each categories as category (category.id)}<option value={category.id}>{category.name}</option>{/each}
    </select>
    <input
      class="input"
      type="search"
      aria-label="Search transactions"
      placeholder="Hledat · Search…"
      bind:value={search}
      onkeydown={(event) => {
        if (event.key === 'Enter') query = search;
      }}
    />
    <button class="btn btn-secondary btn-sm" type="button" onclick={() => (query = search)}>Search</button>
    <select class="select compact" aria-label="Limit" bind:value={limit}>
      <option value={50}>50</option>
      <option value={100}>100</option>
      <option value={200}>200</option>
    </select>
  </div>
</section>

{#if uncategorized.length > 0}
  <section class="panel uncategorized" aria-label="Uncategorized">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Needs attention</div>
        <h2 style="margin-top:.3rem">Bez kategorie · Uncategorized ({uncategorized.length})</h2>
      </div>
      <span class="badge badge-amber">rules → categories</span>
    </div>
    <div class="panel-body tight">
      {#each uncategorized.slice(0, 6) as tx (tx.id)}
        <div class="triage-row">
          <div class="account-copy">
            <strong>{tx.description || tx.counterparty || '—'}</strong>
            <span class="muted">{formatDate(tx.posted_at)} · {accountName.get(tx.account_id) ?? `účet ${tx.account_id}`}</span>
          </div>
          <span class="mono amount-cell" class:negative={tx.amount_minor < 0}>{txAmount(tx)}</span>
          <select
            class="select compact"
            aria-label={`Set category for ${tx.description || tx.id}`}
            disabled={busy === `category-${tx.id}`}
            value=""
            onchange={(event) => setCategory(tx, event.currentTarget.value)}
          >
            <option value="">Set category…</option>
            {#each categories as category (category.id)}<option value={category.id}>{category.name}</option>{/each}
          </select>
        </div>
      {/each}
    </div>
  </section>
{/if}

<section class="panel ledger" aria-label="Transactions">
  <div class="panel-header">
    <div>
      <div class="eyebrow">Ledger</div>
      <h2 style="margin-top:.3rem">Záznamy · {transactions.length}</h2>
    </div>
    <span class="hint">negative = expense · negative = výdaj</span>
  </div>
  <div class="panel-body tight">
    {#if loading}
      <div class="skeleton" style="height:14rem"></div>
    {:else if transactions.length === 0}
      <p class="muted" style="padding:1rem 0">No transactions in this range.</p>
    {:else}
      <div class="table-wrap">
        <table class="table">
          <thead>
            <tr><th>Posted</th><th>Description</th><th>Account</th><th>Category</th><th class="num">Amount</th><th></th></tr>
          </thead>
          <tbody>
            {#each transactions as tx (tx.id)}
              <tr>
                <td class="mono">{formatDate(tx.posted_at)}</td>
                <td>
                  <strong>{tx.description || '—'}</strong>
                  {#if tx.counterparty && tx.counterparty !== tx.description}<div class="muted note">{tx.counterparty}</div>{/if}
                </td>
                <td>{accountName.get(tx.account_id) ?? `účet ${tx.account_id}`}</td>
                <td>
                  <select
                    class="select compact"
                    aria-label={`Category for ${tx.description || tx.id}`}
                    disabled={busy === `category-${tx.id}`}
                    value={tx.category_id ?? ''}
                    onchange={(event) => setCategory(tx, event.currentTarget.value)}
                  >
                    <option value="">—</option>
                    {#each categories as category (category.id)}<option value={category.id}>{category.name}</option>{/each}
                  </select>
                </td>
                <td class="num mono amount-cell" class:negative={tx.amount_minor < 0}>{txAmount(tx)}</td>
                <td>
                  <button
                    class="btn btn-sm btn-ghost"
                    type="button"
                    aria-label={`Delete ${tx.description || tx.id}`}
                    disabled={busy === `delete-${tx.id}`}
                    onclick={() => remove(tx)}
                  >
                    <Icon name="trash" size={14} />
                  </button>
                </td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
    {/if}
  </div>
</section>

<div class="money-grid">
  <section class="panel" aria-label="Add transaction">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Manual entry</div>
        <h2 style="margin-top:.3rem">Přidat transakci</h2>
      </div>
    </div>
    <div class="panel-body">
      <div class="inline-form">
        <input
          class="input"
          type="text"
          aria-label="Description"
          placeholder="Popis · Description…"
          bind:value={newDescription}
          onkeydown={(event) => {
            if (event.key === 'Enter') void addTransaction();
          }}
        />
        <input class="input amount" type="number" step="0.01" aria-label="Amount" placeholder="−1234.56" bind:value={newAmount} />
      </div>
      <div class="inline-form">
        <select class="select" aria-label="Account" bind:value={newAccount}>
          {#each accounts as account (account.id)}<option value={account.id}>{account.name}</option>{/each}
        </select>
        <select class="select" aria-label="Category" bind:value={newCategory}>
          <option value={null}>Bez kategorie</option>
          {#each categories as category (category.id)}<option value={category.id}>{category.name}</option>{/each}
        </select>
        <input class="input date" type="date" aria-label="Date" bind:value={newDate} />
      </div>
      <button class="btn btn-primary btn-sm" type="button" disabled={busy === 'add-transaction' || !newAmount.trim() || newAccount === null} onclick={addTransaction}>
        <Icon name="plus" size={14} />
        Add transaction
      </button>
      <p class="hint">Částka se převede na haléře před odesláním · amount is converted to minor units before POST.</p>
    </div>
  </section>

  <section class="panel" aria-label="CSV import">
    <div class="panel-header">
      <div>
        <div class="eyebrow">CSV fallback</div>
        <h2 style="margin-top:.3rem">Import výpisu</h2>
      </div>
    </div>
    <div class="panel-body">
      <div class="inline-form">
        <input class="input" type="text" aria-label="Filename" placeholder="vypis.csv" bind:value={importFilename} />
        <button class="btn btn-secondary btn-sm" type="button" disabled={busy === 'import' || !importCsv.trim() || !importFilename.trim()} onclick={runImport}>
          <Icon name="upload" size={14} />
          Import
        </button>
      </div>
      <textarea
        class="textarea"
        aria-label="CSV contents"
        rows="5"
        placeholder="Datum;Popis;Částka&#10;2026-11-17;Oběd;-1234.56"
        bind:value={importCsv}
      ></textarea>
      {#if batch}
        <div class="batch">
          <span class="badge badge-sage">batch #{batch.id}</span>
          <span class="muted hint">
            {batch.inserted} inserted · {batch.skipped_duplicate} duplicates · {batch.skipped_invalid} invalid
          </span>
          <button class="btn btn-ghost btn-sm" type="button" disabled={busy === 'batch'} onclick={refreshBatch}>
            Check status
          </button>
        </div>
      {:else}
        <p class="hint">Profiles and rules are applied by the server; duplicate rows are skipped by dedupe hash.</p>
      {/if}
    </div>
  </section>
</div>

<style>
  .filters {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.5rem;
    padding: 0.9rem 1.1rem;
  }

  .filters :global(.input),
  .filters :global(.select) {
    width: auto;
    min-height: 2.2rem;
    padding: 0.35rem 0.5rem;
    font-size: 0.74rem;
  }

  .filters .month {
    min-width: 9rem;
  }

  .select.compact {
    width: auto;
    min-width: 7rem;
    padding: 0.3rem 0.45rem;
    font-size: 0.7rem;
  }

  .uncategorized,
  .ledger {
    margin-bottom: 1rem;
  }

  .triage-row {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    padding: 0.55rem 0.1rem;
    border-bottom: 1px solid rgb(var(--line) / 0.55);
  }

  .triage-row:last-child {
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
    font-size: 0.76rem;
    font-weight: 550;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .account-copy .muted {
    font-size: 0.62rem;
  }

  .amount-cell {
    font-size: 0.74rem;
    white-space: nowrap;
  }

  .amount-cell.negative {
    color: rgb(var(--rose));
  }

  .note {
    max-width: 20rem;
    overflow: hidden;
    font-size: 0.66rem;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .hint {
    color: rgb(var(--muted));
    font-size: 0.66rem;
  }

  .money-grid {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
    gap: 1rem;
    align-items: start;
  }

  .inline-form {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    margin-bottom: 0.55rem;
  }

  .inline-form .input:first-child {
    flex: 1;
    min-width: 0;
  }

  .inline-form .amount {
    width: 8rem;
  }

  .inline-form .date {
    width: 10rem;
  }

  .batch {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.5rem;
    margin-top: 0.6rem;
  }

  @media (max-width: 1000px) {
    .money-grid {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
