<script lang="ts">
  import { onMount } from 'svelte';
  import ActivityBars from '../lib/components/ActivityBars.svelte';
  import Donut from '../lib/components/Donut.svelte';
  import EmptyState from '../lib/components/EmptyState.svelte';
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import StatCard from '../lib/components/StatCard.svelte';
  import { analyzeReviews, lifecycleDistribution, ratingLabel } from '../lib/analytics';
  import { errorMessage } from '../lib/api';
  import { cardPreview } from '../lib/flds';
  import {
    daysAgo,
    formatDate,
    formatDuration,
    formatPercent,
    plural,
  } from '../lib/format';
  import { decks } from '../lib/stores/decks.svelte';
  import { api } from '../lib/api';
  import type { Card, QueueCard, Review } from '../lib/types';

  let loading = $state(true);
  let error = $state('');
  let cards = $state<Card[]>([]);
  let reviews = $state<Review[]>([]);
  let queue = $state<QueueCard[]>([]);

  const now = new Date();
  const hour = now.getHours();
  const greeting = hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening';
  const todayLabel = new Intl.DateTimeFormat(undefined, {
    weekday: 'long',
    month: 'long',
    day: 'numeric',
  }).format(now);

  const scopedReviews = $derived(reviews.filter((r) => r.review_time >= daysAgo(30).getTime()));
  const analytics = $derived(analyzeReviews(reviews, cards, 30));
  const lifecycle = $derived(lifecycleDistribution(queue));
  const reviewedToday = $derived(analytics.daily.at(-1)?.reviews ?? 0);
  const reviewedWeek = $derived(
    reviews.filter((review) => review.review_time >= daysAgo(7).getTime()).length,
  );

  const deckCounts = $derived.by(() => {
    const map = new Map<string, number>();
    for (const card of cards) {
      const name = card.deck_name ?? 'Unfiled';
      map.set(name, (map.get(name) ?? 0) + 1);
    }
    return [...map.entries()].sort((a, b) => b[1] - a[1]);
  });

  const recentReviews = $derived(reviews.slice(-6).reverse());
  const cardById = $derived(new Map(cards.map((card) => [card.id, card])));
  const queueCount = $derived(queue.length);

  async function load(): Promise<void> {
    loading = true;
    error = '';
    try {
      const [allCards, allReviews, plan] = await Promise.all([
        api.listAllCards(),
        api.listAllReviews({ startDate: daysAgo(120).getTime(), maxReviews: 5000 }),
        api.createSession({ max_cards: 1000, easy_day_factor: 1, cooldown_seconds: 0 }),
        decks.ensure(),
      ]);
      cards = allCards;
      reviews = allReviews;
      queue = plan.queue;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      loading = false;
    }
  }

  onMount(load);
</script>

<PageHeader
  eyebrow={todayLabel}
  title={`${greeting}.`}
  lede="A clear view of what is due, what is moving, and what deserves your attention next."
>
  <button class="btn btn-secondary" type="button" onclick={load} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <a class="btn btn-primary" href="#/review">
    <Icon name="play" size={15} />
    Begin review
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

{#if loading}
  <div class="stack">
    <div class="skeleton" style="height:11rem"></div>
    <div class="grid grid-4">
      {#each [0, 1, 2, 3] as slot (slot)}
        <div class="skeleton" style="height:7.5rem"></div>
      {/each}
    </div>
    <div class="skeleton" style="height:18rem"></div>
  </div>
{:else if cards.length === 0}
  <div class="panel">
    <EmptyState
      title="Your desk is ready for its first deck."
      description="Import an Anki .apkg archive to bring your notes and review history into Academic OS, or create a deck and add a card by hand."
      icon="upload"
    >
      <div class="row" style="justify-content:center">
        <a class="btn btn-primary" href="#/import">
          <Icon name="upload" size={15} />
          Import cards
        </a>
        <a class="btn btn-secondary" href="#/decks">Create a deck</a>
      </div>
    </EmptyState>
  </div>
{:else}
  <section class="session-banner">
    <div class="banner-copy">
      <div class="eyebrow" style="color:#c7d0ca">Today's session</div>
      <h2>
        {#if queueCount}
          {plural(queueCount, 'card')} ready when you are.
        {:else}
          Nothing queued. A good day to get ahead.
        {/if}
      </h2>
      <p>
        {#if queueCount}
          Your queue mixes {lifecycle.find((bucket) => bucket.tone === 'review')?.value ?? 0} review
          cards with {lifecycle.find((bucket) => bucket.tone === 'new')?.value ?? 0} new ones.
          Roughly {formatDuration(Math.max(queueCount, 1) * 28_000)} at a calm pace.
        {:else}
          You have already cleared today's sessions. Browse a deck or add fresh material for
          tomorrow.
        {/if}
      </p>
      <div class="banner-actions">
        <a class="btn btn-accent" href="#/review">
          <Icon name="play" size={15} />
          {queueCount ? 'Start session' : 'Review anyway'}
        </a>
        <a class="btn btn-outline-light" href="#/decks">Browse decks</a>
      </div>
    </div>
    <div class="banner-card-stack" aria-hidden="true">
      <span class="ghost-card ghost-card-2"></span>
      <span class="ghost-card ghost-card-1"></span>
      <div class="session-ticket">
        <span class="ticket-kicker">Study queue</span>
        <strong>{queueCount}</strong>
        <span class="ticket-label">cards</span>
        <span class="ticket-line"></span>
        <span class="ticket-meta">
          {formatPercent(analytics.retention)} retention · {analytics.streak}d streak
        </span>
      </div>
    </div>
  </section>

  <section class="grid grid-4" style="margin-bottom:1rem" aria-label="Study summary">
    <StatCard
      label="Ready to review"
      value={queueCount}
      detail={`${lifecycle.find((bucket) => bucket.tone === 'new')?.value ?? 0} new cards in the mix`}
      icon="layers"
      tone="accent"
    />
    <StatCard
      label="Reviewed today"
      value={reviewedToday}
      detail={`${reviewedWeek} in the last 7 days`}
      icon="clock"
      tone="sage"
    />
    <StatCard
      label="30-day retention"
      value={formatPercent(analytics.retention)}
      detail={`${scopedReviews.length} reviews considered`}
      icon="chart"
      tone="amber"
    />
    <StatCard
      label="Current streak"
      value={`${analytics.streak}d`}
      detail={
        analytics.streak > 0 ? 'Keep the thread unbroken' : 'One review starts the streak'
      }
      icon="flame"
    />
  </section>

  <section class="dashboard-grid">
    <div class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Momentum</div>
          <h2 style="margin-top:.3rem">Last 30 days</h2>
        </div>
        <a class="btn btn-sm btn-ghost" href="#/analytics">
          Full analytics
          <Icon name="arrow-right" size={14} />
        </a>
      </div>
      <div class="panel-body">
        <ActivityBars data={analytics.daily} limit={30} />
        <div class="activity-footer">
          <span><strong>{analytics.reviews}</strong> reviews</span>
          <span><strong>{analytics.activeDays}</strong> active days</span>
          <span><strong>{formatDuration(analytics.averageDurationMs)}</strong> avg. answer</span>
        </div>
      </div>
    </div>

    <div class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Card states</div>
          <h2 style="margin-top:.3rem">The mix</h2>
        </div>
      </div>
      <div class="panel-body">
        <Donut segments={lifecycle} centerValue={queueCount} centerLabel="in queue" />
      </div>
    </div>
  </section>

  <section class="dashboard-grid wide-left">
    <div class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Decks</div>
          <h2 style="margin-top:.3rem">Where the work lives</h2>
        </div>
        <a class="btn btn-sm btn-ghost" href="#/decks">
          All decks
          <Icon name="arrow-right" size={14} />
        </a>
      </div>
      <div class="panel-body tight">
        {#if deckCounts.length === 0}
          <p class="muted" style="padding:1rem 0">No deck has cards yet.</p>
        {:else}
          <div class="deck-bars">
            {#each deckCounts.slice(0, 6) as [name, count], index}
              <a class="deck-bar-row" href={`#/cards?deck=${encodeURIComponent(name)}`}>
                <span class="deck-rank">{String(index + 1).padStart(2, '0')}</span>
                <span class="deck-bar-main">
                  <span class="deck-bar-title">
                    <span>{name}</span>
                    <span class="mono muted">{count}</span>
                  </span>
                  <span class="progress-track">
                    <span
                      class="progress-fill"
                      style={`width:${Math.max(4, (count / deckCounts[0][1]) * 100)}%`}
                    ></span>
                  </span>
                </span>
                <Icon name="chevron-right" size={14} />
              </a>
            {/each}
          </div>
        {/if}
      </div>
    </div>

    <div class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Recent</div>
          <h2 style="margin-top:.3rem">Last touches</h2>
        </div>
      </div>
      <div class="panel-body tight">
        {#if recentReviews.length === 0}
          <p class="muted" style="padding:1rem 0">Reviews will appear here.</p>
        {:else}
          <div class="recent-list">
            {#each recentReviews as review}
              {@const card = cardById.get(review.card_id)}
              <div class="recent-row">
                <span class="rating-stamp rating-{review.rating}">{review.rating}</span>
                <span class="recent-copy">
                  <strong>{card ? cardPreview(card, 46) : `Card ${review.card_id}`}</strong>
                  <span>{card?.deck_name ?? 'Unfiled'} · {ratingLabel(review.rating)}</span>
                </span>
                <span class="mono muted recent-time">{formatDate(review.review_time)}</span>
              </div>
            {/each}
          </div>
        {/if}
      </div>
    </div>
  </section>
{/if}

<style>
  .session-banner {
    position: relative;
    display: grid;
    grid-template-columns: minmax(0, 1.3fr) minmax(14rem, 0.7fr);
    gap: 1rem;
    align-items: center;
    min-height: 14.5rem;
    margin-bottom: 1rem;
    padding: clamp(1.5rem, 3vw, 2.3rem);
    overflow: hidden;
    border-radius: 1.3rem;
    color: #f6f1e8;
    background:
      radial-gradient(circle at 82% 30%, rgba(190, 91, 54, 0.42), transparent 20rem),
      linear-gradient(145deg, #273731 0%, #1b2622 74%);
    box-shadow: 0 30px 60px -36px rgba(30, 42, 38, 0.8);
  }

  .session-banner::after {
    position: absolute;
    right: -6rem;
    bottom: -10rem;
    width: 25rem;
    height: 25rem;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 50%;
    content: '';
    box-shadow: 0 0 0 3.5rem rgba(255, 255, 255, 0.02);
  }

  .banner-copy {
    position: relative;
    z-index: 1;
  }

  .banner-copy h2 {
    max-width: 31rem;
    margin: 0.65rem 0 0.7rem;
    font-size: clamp(1.8rem, 3vw, 2.55rem);
    font-weight: 430;
  }

  .banner-copy p {
    max-width: 34rem;
    color: #b9c4bd;
    font-size: 0.86rem;
  }

  .banner-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 0.6rem;
    margin-top: 1.3rem;
  }

  .btn-outline-light {
    border-color: rgba(255, 255, 255, 0.2);
    color: #f4f0e8;
    background: transparent;
  }

  .btn-outline-light:hover {
    background: rgba(255, 255, 255, 0.07);
  }

  .banner-card-stack {
    position: relative;
    z-index: 1;
    display: grid;
    place-items: center;
    min-height: 11rem;
  }

  .ghost-card,
  .session-ticket {
    position: absolute;
    width: 11.5rem;
    height: 8.4rem;
    border: 1px solid rgba(255, 255, 255, 0.13);
    border-radius: 0.85rem;
  }

  .ghost-card-2 {
    transform: translate(1.4rem, -1rem) rotate(7deg);
    background: rgba(255, 255, 255, 0.045);
  }

  .ghost-card-1 {
    transform: translate(0.7rem, 0) rotate(3deg);
    background: rgba(255, 255, 255, 0.07);
  }

  .session-ticket {
    display: flex;
    flex-direction: column;
    padding: 1rem;
    background: #f8f3e9;
    color: rgb(var(--ink));
    box-shadow: 0 22px 45px -22px rgba(0, 0, 0, 0.65);
    transform: rotate(-2deg);
  }

  .ticket-kicker {
    color: rgb(var(--muted));
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.56rem;
    letter-spacing: 0.11em;
    text-transform: uppercase;
  }

  .session-ticket strong {
    margin-top: 0.15rem;
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 2.6rem;
    font-weight: 500;
    letter-spacing: -0.04em;
    line-height: 1;
  }

  .ticket-label {
    color: rgb(var(--muted));
    font-size: 0.66rem;
  }

  .ticket-line {
    height: 1px;
    margin: auto 0 0.5rem;
    background: rgb(var(--line));
  }

  .ticket-meta {
    color: rgb(var(--muted));
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.53rem;
    letter-spacing: 0.02em;
  }

  .dashboard-grid {
    display: grid;
    grid-template-columns: minmax(0, 2fr) minmax(17rem, 0.9fr);
    gap: 1rem;
    margin-bottom: 1rem;
  }

  .dashboard-grid.wide-left {
    grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr);
  }

  .activity-footer {
    display: flex;
    flex-wrap: wrap;
    gap: 1.4rem;
    margin-top: 0.9rem;
    padding-top: 0.85rem;
    border-top: 1px solid rgb(var(--line) / 0.6);
    color: rgb(var(--muted));
    font-size: 0.7rem;
  }

  .activity-footer strong {
    margin-right: 0.2rem;
    color: rgb(var(--ink));
    font-weight: 600;
  }

  .deck-bars {
    display: flex;
    flex-direction: column;
  }

  .deck-bar-row {
    display: flex;
    align-items: center;
    gap: 0.8rem;
    padding: 0.68rem 0.2rem;
    border-bottom: 1px solid rgb(var(--line) / 0.55);
  }

  .deck-bar-row:last-child {
    border-bottom: 0;
  }

  .deck-bar-row:hover .deck-bar-title > span:first-child {
    color: rgb(var(--accent));
  }

  .deck-rank {
    color: #b1ad9f;
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.57rem;
  }

  .deck-bar-main {
    flex: 1;
    min-width: 0;
  }

  .deck-bar-title {
    display: flex;
    justify-content: space-between;
    gap: 1rem;
    margin-bottom: 0.35rem;
    font-size: 0.78rem;
  }

  .deck-bar-title > span:first-child {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    transition: color 140ms ease;
  }

  .progress-track {
    display: block;
    height: 0.24rem;
    overflow: hidden;
    border-radius: 999px;
    background: rgb(var(--line) / 0.55);
  }

  .progress-fill {
    display: block;
    height: 100%;
    border-radius: inherit;
    background: rgb(var(--sage) / 0.6);
  }

  .recent-list {
    display: flex;
    flex-direction: column;
  }

  .recent-row {
    display: flex;
    align-items: center;
    gap: 0.7rem;
    padding: 0.65rem 0.15rem;
    border-bottom: 1px solid rgb(var(--line) / 0.55);
  }

  .recent-row:last-child {
    border-bottom: 0;
  }

  .rating-stamp {
    display: grid;
    flex: 0 0 auto;
    place-items: center;
    width: 1.65rem;
    height: 1.65rem;
    border-radius: 50%;
    color: #fff;
    background: rgb(var(--sage));
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.62rem;
  }

  .rating-1 {
    background: rgb(var(--rose));
  }

  .rating-2 {
    background: rgb(var(--amber));
  }

  .rating-3 {
    background: rgb(var(--sage));
  }

  .rating-4 {
    background: #3f6b54;
  }

  .recent-copy {
    display: flex;
    flex: 1;
    flex-direction: column;
    min-width: 0;
    line-height: 1.3;
  }

  .recent-copy strong {
    overflow: hidden;
    font-size: 0.75rem;
    font-weight: 550;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .recent-copy span {
    margin-top: 0.15rem;
    overflow: hidden;
    color: rgb(var(--muted));
    font-size: 0.64rem;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .recent-time {
    flex: 0 0 auto;
    font-size: 0.55rem;
  }

  @media (max-width: 940px) {
    .dashboard-grid,
    .dashboard-grid.wide-left {
      grid-template-columns: minmax(0, 1fr);
    }
  }

  @media (max-width: 700px) {
    .session-banner {
      grid-template-columns: minmax(0, 1fr);
    }

    .banner-card-stack {
      display: none;
    }
  }
</style>
