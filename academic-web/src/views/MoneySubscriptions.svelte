<script lang="ts">
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import MoneyTabs from '../lib/components/MoneyTabs.svelte';
  import { api, errorMessage } from '../lib/api';
  import { formatDate } from '../lib/format';
  import { formatMoney } from '../lib/money';
  import type { MoneyAccount, MoneyCategory, MoneyRecurring } from '../lib/types';

  let series = $state<MoneyRecurring[]>([]);
  let accounts = $state<MoneyAccount[]>([]);
  let categories = $state<MoneyCategory[]>([]);
  let loading = $state(true);
  let error = $state('');
  let reloadToken = $state(0);
  let statusFilter = $state('all');

  const accountName = $derived(new Map(accounts.map((account) => [account.id, account.name])));
  const categoryName = $derived(new Map(categories.map((category) => [category.id, category.name])));
  const statuses = $derived([...new Set(series.map((item) => item.status))].sort());
  const visible = $derived(
    series
      .filter((item) => statusFilter === 'all' || item.status === statusFilter)
      .sort((a, b) => (a.next_expected_at ?? '9999').localeCompare(b.next_expected_at ?? '9999')),
  );
  const monthlyBurden = $derived(
    series
      .filter((item) => item.status !== 'cancelled')
      .reduce((total, item) => total + monthlyCost(item), 0),
  );
  const upcoming = $derived(
    series
      .filter((item) => {
        if (!item.next_expected_at) return false;
        const days = (Date.parse(item.next_expected_at) - Date.now()) / 86_400_000;
        return days >= 0 && days <= 7;
      })
      .sort((a, b) => (a.next_expected_at ?? '').localeCompare(b.next_expected_at ?? '')),
  );
  const currency = $derived(accounts[0]?.currency ?? 'CZK');

  function monthlyCost(item: MoneyRecurring): number {
    const cadence = item.cadence.toLowerCase();
    if (/week/.test(cadence)) return Math.round((item.amount_minor_avg * 52) / 12);
    if (/year|annual/.test(cadence)) return Math.round(item.amount_minor_avg / 12);
    if (/day/.test(cadence)) return item.amount_minor_avg * 30;
    return item.amount_minor_avg;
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
      loadPart(() => api.listMoneyRecurring(), (value) => (series = value.series ?? [])),
      loadPart(() => api.listMoneyAccounts(), (value) => (accounts = value.accounts ?? [])),
      loadPart(() => api.listMoneyCategories(), (value) => (categories = value.categories ?? [])),
    ]);
    loading = false;
  }

  $effect(() => {
    void reloadToken;
    void load();
  });
</script>

<PageHeader
  eyebrow="Peníze · Money"
  title="Odběry."
  lede="Recurring series detected from consistent transactions. Three matches promote a series into a subscription — the next charge is visible before it lands."
>
  <button class="btn btn-secondary" type="button" onclick={() => (reloadToken += 1)} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <a class="btn btn-primary" href="#/money/insights">
    <Icon name="chart" size={15} />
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

<section class="grid grid-3 stats" aria-label="Recurring at a glance">
  <div class="panel stat">
    <div class="eyebrow">Měsíční zátěž · Monthly burden</div>
    <strong>{formatMoney(monthlyBurden, currency)}</strong>
    <span class="muted">normalized from each cadence</span>
  </div>
  <div class="panel stat">
    <div class="eyebrow">Série · Series</div>
    <strong>{series.length}</strong>
    <span class="muted">{statuses.length} statuses</span>
  </div>
  <div class="panel stat">
    <div class="eyebrow">Brzy · Next 7 days</div>
    <strong class:due={upcoming.length > 0}>{upcoming.length}</strong>
    <span class="muted">
      {upcoming[0] ? `${upcoming[0].merchant_key} · ${formatDate(upcoming[0].next_expected_at)}` : 'no charges due'}
    </span>
  </div>
</section>

{#if upcoming.length > 0}
  <section class="panel" aria-label="Upcoming charges">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Pre-charge alerts</div>
        <h2 style="margin-top:.3rem">Blížící se platby</h2>
      </div>
      <span class="badge badge-amber">7 dní · days</span>
    </div>
    <div class="panel-body tight">
      {#each upcoming as item (item.id)}
        <div class="triage-row">
          <Icon name="clock" size={15} />
          <div class="account-copy">
            <strong>{item.merchant_key}</strong>
            <span class="muted">{formatDate(item.next_expected_at)} · {item.cadence}</span>
          </div>
          <span class="mono due-amount">{formatMoney(item.amount_minor_avg, currency)}</span>
        </div>
      {/each}
    </div>
  </section>
{/if}

<section class="panel" aria-label="Recurring series">
  <div class="panel-header">
    <div>
      <div class="eyebrow">Detected flows</div>
      <h2 style="margin-top:.3rem">Pravidelné platby · Recurring</h2>
    </div>
    <select class="select compact" aria-label="Filter by status" bind:value={statusFilter}>
      <option value="all">all statuses</option>
      {#each statuses as status (status)}<option value={status}>{status}</option>{/each}
    </select>
  </div>
  <div class="panel-body tight">
    {#if loading}
      <div class="skeleton" style="height:14rem"></div>
    {:else if visible.length === 0}
      <p class="muted" style="padding:1rem 0">No recurring series yet. They appear after repeated, consistent transactions.</p>
    {:else}
      <div class="table-wrap">
        <table class="table">
          <thead>
            <tr><th>Merchant</th><th>Account</th><th>Cadence</th><th class="num">Avg</th><th class="num">/ month</th><th>Next expected</th><th>Status</th></tr>
          </thead>
          <tbody>
            {#each visible as item (item.id)}
              <tr>
                <td>
                  <strong>{item.merchant_key}</strong>
                  <div class="muted note">
                    {categoryName.get(item.category_id ?? -1) ?? 'bez kategorie'}
                    {item.confidence !== null ? ` · ${Math.round(item.confidence * 100)}% jistota` : ''}
                  </div>
                </td>
                <td>{accountName.get(item.account_id ?? -1) ?? '—'}</td>
                <td><span class="chip">{item.cadence}</span></td>
                <td class="num mono">{formatMoney(item.amount_minor_avg, currency)}</td>
                <td class="num mono muted">{formatMoney(monthlyCost(item), currency)}</td>
                <td class="mono">{item.next_expected_at ? formatDate(item.next_expected_at) : '—'}</td>
                <td><span class="badge" class:badge-sage={item.status === 'active'}>{item.status}</span></td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
    {/if}
    <p class="hint">Series are read-only here; CSV imports and the finance_recurring job maintain them.</p>
  </div>
</section>

<style>
  .stats {
    margin-bottom: 1rem;
  }

  .panel:last-child {
    margin-bottom: 0;
  }

  .panel + .panel {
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

  .stat strong.due {
    color: rgb(var(--amber));
  }

  .stat .muted {
    font-size: 0.66rem;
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

  .due-amount {
    color: rgb(var(--rose));
    font-size: 0.76rem;
  }

  .note {
    max-width: 18rem;
    overflow: hidden;
    font-size: 0.66rem;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .hint {
    color: rgb(var(--muted));
    font-size: 0.66rem;
  }

  .select.compact {
    width: auto;
    min-width: 8rem;
    min-height: 2.2rem;
    padding: 0.35rem 0.5rem;
    font-size: 0.72rem;
  }
</style>
