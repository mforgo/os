<script lang="ts">
  import { onMount } from 'svelte';
  import ActivityBars from '../lib/components/ActivityBars.svelte';
  import Donut from '../lib/components/Donut.svelte';
  import EmptyState from '../lib/components/EmptyState.svelte';
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import StatCard from '../lib/components/StatCard.svelte';
  import { analyzeReviews, lifecycleDistribution, ratingLabel } from '../lib/analytics';
  import { api, errorMessage } from '../lib/api';
  import {
    formatDuration,
    formatNumber,
    formatPercent,
    plural,
  } from '../lib/format';
  import { toasts } from '../lib/stores/toasts.svelte';
  import type { Card, QueueCard, Review } from '../lib/types';

  type Range = 30 | 90 | 365 | null;

  let reviews = $state<Review[]>([]);
  let cards = $state<Card[]>([]);
  let queue = $state<QueueCard[]>([]);
  let loading = $state(true);
  let error = $state('');
  let range = $state<Range>(90);

  const days = $derived(range);
  const summary = $derived(analyzeReviews(reviews, cards, days));
  const lifecycle = $derived(lifecycleDistribution(queue));
  const queueTotal = $derived(queue.length);

  const deckStats = $derived.by(() => {
    const cardDecks = new Map(cards.map((card) => [card.id, card.deck_name ?? 'Unfiled']));
    const buckets = new Map<string, { reviews: number; durations: number[]; passed: number }>();
    for (const review of reviews) {
      const deck = cardDecks.get(review.card_id) ?? 'Unfiled';
      const bucket = buckets.get(deck) ?? { reviews: 0, durations: [], passed: 0 };
      bucket.reviews += 1;
      bucket.durations.push(review.duration_ms);
      if (review.rating >= 3) bucket.passed += 1;
      buckets.set(deck, bucket);
    }
    return [...buckets.entries()]
      .map(([deck, bucket]) => {
        const durations = [...bucket.durations].sort((a, b) => a - b);
        const p95 = durations[Math.min(durations.length - 1, Math.floor(durations.length * 0.95))] ?? 0;
        const average =
          durations.reduce((sum, duration) => sum + duration, 0) / Math.max(1, durations.length);
        return {
          deck,
          reviews: bucket.reviews,
          retention: bucket.passed / bucket.reviews,
          average,
          p95,
        };
      })
      .sort((a, b) => b.reviews - a.reviews);
  });

  const ratingTotal = $derived(
    Object.values(summary.ratings).reduce((sum, value) => sum + value, 0),
  );

  const maxDeckReviews = $derived(Math.max(1, ...deckStats.map((row) => row.reviews)));

  function setRange(value: Range): void {
    range = value;
  }

  async function load(): Promise<void> {
    loading = true;
    error = '';
    try {
      const [allReviews, allCards, session] = await Promise.all([
        api.listAllReviews({ maxReviews: 20_000 }),
        api.listAllCards(),
        api.createSession({ max_cards: 5000 }).catch(() => null),
      ]);
      reviews = allReviews;
      cards = allCards;
      queue = session?.queue ?? [];
    } catch (err) {
      error = errorMessage(err);
    } finally {
      loading = false;
    }
  }

  async function refreshQueue(): Promise<void> {
    try {
      const session = await api.createSession({ max_cards: 5000 });
      queue = session.queue;
    } catch (err) {
      toasts.error(errorMessage(err));
    }
  }

  onMount(load);
</script>

<PageHeader
  eyebrow="Signals"
  title="Analytics."
  lede="Retention, pace, and the shape of the collection. Numbers are descriptive, not a verdict."
>
  <button class="btn btn-secondary" type="button" onclick={load} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <a class="btn btn-primary" href="#/review">
    <Icon name="play" size={15} />
    Start reviewing
  </a>
</PageHeader>

{#if error}
  <div class="alert alert-error" role="alert" style="margin-bottom:1rem">
    <Icon name="alert" size={17} />
    <span>{error}</span>
    <button class="btn btn-sm btn-ghost" style="margin-left:auto" type="button" onclick={load}>
      Retry
    </button>
  </div>
{/if}

<div class="range-bar">
  <div>
    <span class="eyebrow">Observation window</span>
    <p>{range === null ? 'All recorded reviews' : `Last ${range} days`}</p>
  </div>
  <div class="range-tabs" role="group" aria-label="Analytics range">
    {#each [{ label: '30 days', value: 30 }, { label: '90 days', value: 90 }, { label: '1 year', value: 365 }, { label: 'All time', value: null }] as option}
      {@const active = range === option.value}
      <button
        class="range-tab"
        class:active
        type="button"
        onclick={() => setRange(option.value as Range)}
      >
        {option.label}
      </button>
    {/each}
  </div>
</div>

{#if loading}
  <div class="grid grid-4" style="margin-bottom:1rem">
    {#each [0, 1, 2, 3] as slot (slot)}
      <div class="skeleton" style="height:8.5rem"></div>
    {/each}
  </div>
  <div class="skeleton" style="height:18rem;margin-bottom:1rem"></div>
  <div class="grid grid-2">
    <div class="skeleton" style="height:18rem"></div>
    <div class="skeleton" style="height:18rem"></div>
  </div>
{:else if reviews.length === 0}
  <div class="panel">
    <EmptyState
      title="Analytics wakes up after the first review."
      description="There is no history in the selected library yet. Import an Anki package to bring old reviews along, or run a session and come back."
      icon="chart"
    >
      <div class="row" style="justify-content:center">
        <a class="btn btn-primary" href="#/review">
          <Icon name="play" size={15} />
          Start a session
        </a>
        <a class="btn btn-secondary" href="#/import">Import history</a>
      </div>
    </EmptyState>
  </div>
{:else}
  <div class="grid grid-4" style="margin-bottom:1rem">
    <StatCard
      label="Reviews"
      value={formatNumber(summary.reviews)}
      detail={`${plural(summary.cardsReviewed, 'card')} touched`}
      icon="layers"
      tone="ink"
    />
    <StatCard
      label="Retention"
      value={formatPercent(summary.retention)}
      detail={`${formatNumber(summary.daily.filter((day) => day.reviews > 0).length)} active days`}
      icon="chart"
      tone="sage"
    />
    <StatCard
      label="Average time"
      value={formatDuration(summary.averageDurationMs)}
      detail={`${ratingLabel(Math.round(summary.averageRating ?? 0))} average rating`}
      icon="clock"
      tone="amber"
    />
    <StatCard
      label="Current streak"
      value={`${formatNumber(summary.currentStreak)}d`}
      detail={`${formatNumber(summary.streak)} day rhythm`}
      icon="flame"
      tone="accent"
    />
  </div>

  <div class="analytics-grid">
    <section class="panel activity-panel">
      <div class="panel-head">
        <div>
          <span class="eyebrow">Consistency</span>
          <h2>Daily activity.</h2>
        </div>
        <span class="badge">{plural(summary.reviews, 'review')}</span>
      </div>
      <div class="chart-shell">
        <ActivityBars data={summary.daily} limit={range ?? 3650} />
      </div>
      <div class="activity-foot">
        <span><i class="dot accent"></i>Review volume</span>
        <span>Peak day {formatNumber(Math.max(...summary.daily.map((day) => day.reviews)))}</span>
      </div>
    </section>

    <section class="panel lifecycle-panel">
      <div class="panel-head">
        <div>
          <span class="eyebrow">Scheduler state</span>
          <h2>FSRS mix.</h2>
        </div>
        <button
          class="icon-btn"
          type="button"
          aria-label="Refresh scheduler state"
          title="Refresh scheduler state"
          onclick={refreshQueue}
        >
          <Icon name="refresh" size={14} />
        </button>
      </div>
      <Donut
        segments={lifecycle}
        centerValue={queueTotal}
        centerLabel={queueTotal === 1 ? 'card' : 'cards'}
        size={142}
        thickness={14}
      />
      <p class="panel-note">Distribution across the current scheduler queue.</p>
    </section>
  </div>

  <div class="analytics-grid secondary">
    <section class="panel">
      <div class="panel-head">
        <div>
          <span class="eyebrow">Where time goes</span>
          <h2>By deck.</h2>
        </div>
        <span class="badge">{deckStats.length} decks</span>
      </div>
      <div class="deck-table">
        {#each deckStats as row}
          <div class="deck-row">
            <div class="deck-row-top">
              <span>{row.deck}</span>
              <span class="mono">{plural(row.reviews, 'review')}</span>
            </div>
            <div class="deck-meter">
              <span style={`width:${(row.reviews / maxDeckReviews) * 100}%`}></span>
            </div>
            <div class="deck-row-bottom">
              <span>{formatPercent(row.retention)} retained</span>
              <span>{formatDuration(row.average)} avg · {formatDuration(row.p95)} p95</span>
            </div>
          </div>
        {/each}
      </div>
    </section>

    <section class="panel">
      <div class="panel-head">
        <div>
          <span class="eyebrow">Ratings</span>
          <h2>Recall texture.</h2>
        </div>
        <span class="badge">{ratingTotal} reviews</span>
      </div>
      <div class="rating-list">
        {#each [4, 3, 2, 1] as rating}
          {@const value = summary.ratings[rating as 1 | 2 | 3 | 4]}
          {@const share = ratingTotal > 0 ? value / ratingTotal : 0}
          <div class="rating-row">
            <span class="rating-label">{ratingLabel(rating)}</span>
            <div class="rating-meter tone-{rating}">
              <span style={`width:${share * 100}%`}></span>
            </div>
            <span class="rating-count mono">{formatNumber(value)}</span>
            <span class="rating-share mono">{formatPercent(share, 1)}</span>
          </div>
        {/each}
      </div>
      <div class="texture-note">
        <span class="texture-mark"><Icon name="spark" size={16} /></span>
        <p>
          {#if (summary.retention ?? 0) >= 0.9}
            Your recall is holding above 90%. The interval curve can safely stretch.
          {:else if (summary.retention ?? 0) >= 0.8}
            Retention is in the healthy band. Keep the rating buttons honest.
          {:else}
            Retention is below 80%. More “Again” is doing useful work — trust the queue.
          {/if}
        </p>
      </div>
    </section>
  </div>
{/if}

<style>
  .range-bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    margin-bottom: 1rem;
    padding: 0.7rem 0.2rem;
    border-top: 1px solid rgb(var(--line) / 0.75);
    border-bottom: 1px solid rgb(var(--line) / 0.75);
  }

  .range-bar .eyebrow::before {
    display: none;
  }

  .range-bar p {
    margin-top: 0.15rem;
    color: rgb(var(--muted));
    font-size: 0.68rem;
  }

  .range-tabs {
    display: inline-flex;
    padding: 0.18rem;
    border: 1px solid rgb(var(--line) / 0.7);
    border-radius: 99px;
    background: rgb(var(--surface) / 0.65);
  }

  .range-tab {
    padding: 0.32rem 0.7rem;
    border: 0;
    border-radius: 99px;
    color: rgb(var(--muted));
    background: transparent;
    font-size: 0.62rem;
    cursor: pointer;
    transition: all 140ms ease;
  }

  .range-tab:hover {
    color: rgb(var(--ink));
  }

  .range-tab.active {
    color: rgb(var(--paper));
    background: rgb(var(--ink));
  }

  .analytics-grid {
    display: grid;
    grid-template-columns: minmax(0, 2.05fr) minmax(17rem, 0.95fr);
    gap: 1rem;
    margin-bottom: 1rem;
  }

  .analytics-grid.secondary {
    grid-template-columns: minmax(0, 1.45fr) minmax(0, 1fr);
  }

  .activity-panel,
  .lifecycle-panel,
  .analytics-grid.secondary .panel {
    padding: 1.25rem;
  }

  .panel-head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 1rem;
    margin-bottom: 1rem;
  }

  .panel-head h2 {
    margin-top: 0.12rem;
    font-size: 1.35rem;
  }

  .chart-shell {
    min-height: 12.5rem;
    padding: 0.5rem 0.2rem 0;
  }

  .activity-foot {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    margin-top: 0.8rem;
    color: rgb(var(--muted));
    font-size: 0.6rem;
  }

  .activity-foot span:first-child {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
  }

  .dot {
    display: inline-block;
    width: 0.4rem;
    height: 0.4rem;
    border-radius: 50%;
  }

  .dot.accent {
    background: rgb(var(--accent));
  }

  .panel-note {
    margin-top: 0.9rem;
    padding-top: 0.7rem;
    border-top: 1px solid rgb(var(--line) / 0.55);
    color: rgb(var(--muted));
    font-size: 0.58rem;
    text-align: center;
  }

  .deck-table {
    display: flex;
    flex-direction: column;
    gap: 0.9rem;
  }

  .deck-row {
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
  }

  .deck-row-top,
  .deck-row-bottom {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 1rem;
  }

  .deck-row-top {
    font-size: 0.72rem;
  }

  .deck-row-top span:first-child {
    font-weight: 550;
  }

  .deck-row-top .mono {
    color: rgb(var(--muted));
    font-size: 0.54rem;
  }

  .deck-meter {
    height: 4px;
    overflow: hidden;
    border-radius: 99px;
    background: rgb(var(--line) / 0.35);
  }

  .deck-meter span {
    display: block;
    height: 100%;
    border-radius: inherit;
    background: linear-gradient(90deg, rgb(var(--sage) / 0.7), rgb(var(--sage)));
  }

  .deck-row-bottom {
    color: rgb(var(--muted));
    font-size: 0.55rem;
  }

  .rating-list {
    display: flex;
    flex-direction: column;
    gap: 0.8rem;
  }

  .rating-row {
    display: grid;
    grid-template-columns: 3.2rem minmax(0, 1fr) 2.2rem 2.8rem;
    gap: 0.55rem;
    align-items: center;
  }

  .rating-label {
    font-size: 0.66rem;
    font-weight: 550;
  }

  .rating-meter {
    height: 5px;
    overflow: hidden;
    border-radius: 99px;
    background: rgb(var(--line) / 0.32);
  }

  .rating-meter span {
    display: block;
    height: 100%;
    border-radius: inherit;
  }

  .rating-meter.tone-4 span {
    background: rgb(var(--sage));
  }

  .rating-meter.tone-3 span {
    background: rgb(var(--sage) / 0.62);
  }

  .rating-meter.tone-2 span {
    background: rgb(var(--amber));
  }

  .rating-meter.tone-1 span {
    background: rgb(var(--rose));
  }

  .rating-count {
    color: rgb(var(--muted));
    font-size: 0.58rem;
    text-align: right;
  }

  .rating-share {
    font-size: 0.56rem;
    text-align: right;
  }

  .texture-note {
    display: flex;
    gap: 0.65rem;
    margin-top: 1rem;
    padding: 0.75rem;
    border-radius: 0.65rem;
    background: rgb(var(--accent-soft) / 0.42);
  }

  .texture-mark {
    display: grid;
    place-items: center;
    width: 1.9rem;
    height: 1.9rem;
    flex: 0 0 auto;
    border-radius: 50%;
    color: rgb(var(--accent));
    background: rgb(var(--surface) / 0.55);
  }

  .texture-note p {
    color: rgb(var(--ink) / 0.78);
    font-size: 0.66rem;
    line-height: 1.55;
  }

  @media (max-width: 980px) {
    .analytics-grid,
    .analytics-grid.secondary {
      grid-template-columns: 1fr;
    }
  }

  @media (max-width: 580px) {
    .rating-row {
      grid-template-columns: 3rem minmax(0, 1fr) 2.2rem;
    }

    .rating-share {
      display: none;
    }

    .range-bar {
      align-items: flex-start;
    }
  }
</style>
