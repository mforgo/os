<script lang="ts">
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import MoneyTabs from '../lib/components/MoneyTabs.svelte';
  import { api, errorMessage } from '../lib/api';
  import { formatDate } from '../lib/format';
  import { formatMoney, monthKey, monthLabel, spendName } from '../lib/money';
  import type { MoneyInsights, MoneyNetWorth, MoneyOverview } from '../lib/types';

  let insights = $state<MoneyInsights | null>(null);
  let overview = $state<MoneyOverview | null>(null);
  let netWorth = $state<MoneyNetWorth | null>(null);
  let loading = $state(true);
  let error = $state('');
  let reloadToken = $state(0);
  let month = $state(monthKey());

  const currency = $derived(netWorth?.currency ?? 'CZK');
  const maxDrift = $derived(
    Math.max(1, ...(insights?.category_drift ?? []).map((row) => Math.abs(drift(row)))),
  );
  const overspend = $derived((overview?.expense_minor ?? 0) - (insights?.burn_rate_minor ?? 0));

  function drift(row: { delta_minor?: number; change_minor?: number; current_minor?: number; previous_minor?: number }): number {
    return row.delta_minor ?? row.change_minor ?? (row.current_minor ?? 0) - (row.previous_minor ?? 0);
  }

  function moverAmount(row: { amount_minor?: number; delta_minor?: number }): number {
    return row.delta_minor ?? row.amount_minor ?? 0;
  }

  function moverName(row: { description?: string | null; merchant?: string | null; name?: string | null }): string {
    return row.description ?? row.merchant ?? row.name ?? '—';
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
      loadPart(() => api.getMoneyInsights(), (value) => (insights = value)),
      loadPart(() => api.getMoneyOverview(month), (value) => (overview = value)),
      loadPart(() => api.getNetWorth(), (value) => (netWorth = value)),
    ]);
    loading = false;
  }

  $effect(() => {
    void reloadToken;
    void month;
    void load();
  });
</script>

<PageHeader
  eyebrow="Peníze · Money"
  title="Přehledy."
  lede="Rule-based direction of travel: burn rate, projected month end, category drift and the movers worth a second look."
>
  <button class="btn btn-secondary" type="button" onclick={() => (reloadToken += 1)} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <a class="btn btn-primary" href="#/money/subscriptions">
    <Icon name="refresh" size={15} />
    Odběry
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

<section class="grid grid-4 stats" aria-label="Insight snapshot">
  <div class="panel stat">
    <div class="eyebrow">Burn rate · {monthLabel(month)}</div>
    <strong>{formatMoney(insights?.burn_rate_minor ?? 0, currency)}</strong>
    <span class="muted">průměrné tempo výdajů · daily pace</span>
  </div>
  <div class="panel stat">
    <div class="eyebrow">Projected month end</div>
    <strong class="projected">{formatMoney(insights?.projected_month_end_minor ?? 0, currency)}</strong>
    <span class="muted">
      {#if overspend > 0}above actual spend by {formatMoney(overspend, currency)}{:else}based on current pace{/if}
    </span>
  </div>
  <div class="panel stat">
    <div class="eyebrow">Net worth</div>
    <strong>{formatMoney(netWorth?.total_minor ?? 0, currency)}</strong>
    <span class="muted">as of {netWorth?.as_of?.slice(0, 10) ?? '—'}</span>
  </div>
  <div class="panel stat">
    <div class="eyebrow">Net this month</div>
    <strong class:positive={(overview?.net_minor ?? 0) >= 0} class:negative={(overview?.net_minor ?? 0) < 0}>
      {formatMoney(overview?.net_minor ?? 0, currency, { signDisplay: 'always' })}
    </strong>
    <span class="muted">{formatMoney(overview?.income_minor ?? 0, currency)} in · {formatMoney(overview?.expense_minor ?? 0, currency)} out</span>
  </div>
</section>

<div class="money-grid">
  <section class="panel" aria-label="Category drift">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Month over month</div>
        <h2 style="margin-top:.3rem">Category drift</h2>
      </div>
      <span class="badge">{(insights?.category_drift ?? []).length}</span>
    </div>
    <div class="panel-body tight">
      {#if loading}
        <div class="skeleton" style="height:12rem"></div>
      {:else if (insights?.category_drift ?? []).length === 0}
        <p class="muted" style="padding:1rem 0">Not enough history to compare months yet.</p>
      {:else}
        {#each insights?.category_drift ?? [] as row, index (row.category_id ?? index)}
          {@const delta = drift(row)}
          <div class="drift-row">
            <div class="drift-head">
              <strong>{spendName(row)}</strong>
              <span class="mono" class:up={delta > 0} class:down={delta < 0}>
                {formatMoney(delta, currency, { signDisplay: 'always' })}
              </span>
            </div>
            <div class="bar-track">
              <div class="bar-fill" class:up={delta > 0} class:down={delta < 0} style:width={`${Math.round((Math.abs(delta) / maxDrift) * 100)}%`}></div>
            </div>
            <div class="muted detail">
              {formatMoney(row.current_minor ?? 0, currency)} now · {formatMoney(row.previous_minor ?? 0, currency)} previous
              {#if row.percent !== null && row.percent !== undefined} · {row.percent > 0 ? '+' : ''}{Math.round(row.percent * 100)}%{/if}
            </div>
          </div>
        {/each}
      {/if}
    </div>
  </section>

  <section class="panel" aria-label="Top movers">
    <div class="panel-header">
      <div>
        <div class="eyebrow">What changed</div>
        <h2 style="margin-top:.3rem">Top movers</h2>
      </div>
    </div>
    <div class="panel-body tight">
      {#if (insights?.top_movers ?? []).length === 0}
        <p class="muted" style="padding:1rem 0">No standout moves this month.</p>
      {:else}
        {#each insights?.top_movers ?? [] as row, index (row.description ?? row.merchant ?? index)}
          <div class="mover-row">
            <Icon name={moverAmount(row) < 0 ? 'arrow-right' : 'spark'} size={14} />
            <div class="mover-copy">
              <strong>{moverName(row)}</strong>
              <span class="muted">{row.posted_at ? formatDate(row.posted_at) : 'month total'}</span>
            </div>
            <span class="mono" class:up={moverAmount(row) > 0} class:down={moverAmount(row) < 0}>
              {formatMoney(moverAmount(row), currency, { signDisplay: 'always' })}
            </span>
          </div>
        {/each}
      {/if}
      <p class="hint">Insights are computed by the server from categorized transactions — no extra writes.</p>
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

  .stat strong.projected {
    color: rgb(var(--amber));
  }

  .stat strong.positive {
    color: rgb(var(--sage));
  }

  .stat strong.negative {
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

  .drift-row {
    padding: 0.7rem 0.1rem;
    border-bottom: 1px solid rgb(var(--line) / 0.55);
  }

  .drift-row:last-child {
    border-bottom: 0;
  }

  .drift-head,
  .mover-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.6rem;
    font-size: 0.76rem;
  }

  .drift-head strong {
    font-weight: 550;
  }

  .mono.up,
  .bar-fill.up {
    color: rgb(var(--rose));
  }

  .mono.down {
    color: rgb(var(--sage));
  }

  .bar-fill.up {
    background: rgb(var(--rose) / 0.7);
  }

  .bar-fill.down {
    background: rgb(var(--sage) / 0.7);
  }

  .bar-track {
    height: 0.4rem;
    margin: 0.4rem 0 0.25rem;
    overflow: hidden;
    border-radius: 99px;
    background: rgb(var(--line) / 0.5);
  }

  .bar-fill {
    height: 100%;
    min-width: 2px;
    border-radius: inherit;
  }

  .detail,
  .hint {
    color: rgb(var(--muted));
    font-size: 0.64rem;
  }

  .mover-row {
    padding: 0.55rem 0.1rem;
    border-bottom: 1px solid rgb(var(--line) / 0.55);
  }

  .mover-row:last-of-type {
    border-bottom: 0;
  }

  .mover-copy {
    display: flex;
    flex: 1;
    flex-direction: column;
    min-width: 0;
    line-height: 1.3;
  }

  .mover-copy strong {
    overflow: hidden;
    font-size: 0.75rem;
    font-weight: 550;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .mover-copy .muted {
    font-size: 0.62rem;
  }

  @media (max-width: 1000px) {
    .money-grid {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
