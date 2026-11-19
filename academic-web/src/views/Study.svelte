<script lang="ts">
  import { onMount } from 'svelte';
  import EmptyState from '../lib/components/EmptyState.svelte';
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import StatCard from '../lib/components/StatCard.svelte';
  import { api, errorMessage } from '../lib/api';
  import { formatDateTime, formatRelative, plural, truncate } from '../lib/format';
  import { decks } from '../lib/stores/decks.svelte';
  import type { CardTag, DayPlan } from '../lib/types';

  let plan = $state<DayPlan | null>(null);
  let loading = $state(true);
  let error = $state('');
  let deckValue = $state('');
  let selectedTags = $state<string[]>([]);
  let tagMatch = $state<'all' | 'any'>('all');
  let availableTags = $state<CardTag[]>([]);
  let tagSearch = $state('');
  let requestSeq = 0;

  const reviewEntries = $derived(plan?.reviews.queue ?? []);
  const solveEntries = $derived(plan?.skills.next ?? []);
  const proposal = $derived(plan?.proposal ?? []);
  const tagQuery = $derived(tagSearch.trim().toLowerCase());
  const filteredTags = $derived(
    availableTags.filter(
      (tag) =>
        !selectedTags.includes(tag.name) &&
        (!tagQuery || tag.name.toLowerCase().includes(tagQuery)),
    ),
  );

  async function load(): Promise<void> {
    const requestId = ++requestSeq;
    const deckId = deckValue === '' ? null : Number(deckValue);
    loading = true;
    error = '';
    try {
      const [nextPlan, tagMenu] = await Promise.all([
        api.getDayPlan({
          maxCards: 20,
          maxSolve: 3,
          deckId,
          tags: selectedTags.length ? selectedTags : undefined,
          tagMatch,
        }),
        api.listCardTags(deckId),
      ]);
      if (requestId !== requestSeq) return;
      plan = nextPlan;
      availableTags = tagMenu.tags;
      selectedTags = selectedTags.filter((name) => tagMenu.tags.some((tag) => tag.name === name));
    } catch (failure) {
      if (requestId !== requestSeq) return;
      error = errorMessage(failure);
    } finally {
      if (requestId === requestSeq) loading = false;
    }
  }

  onMount(() => {
    void decks.ensure();
    void load();
  });

  function onDeckChange(): void {
    selectedTags = [];
    void load();
  }

  function toggleTag(name: string): void {
    selectedTags = selectedTags.includes(name)
      ? selectedTags.filter((item) => item !== name)
      : [...selectedTags, name];
    void load();
  }

  function setTagMatch(value: 'all' | 'any'): void {
    tagMatch = value;
    void load();
  }

  function resetFilters(): void {
    deckValue = '';
    selectedTags = [];
    tagMatch = 'all';
    tagSearch = '';
    void load();
  }

  function skillHref(nodeId?: string): string {
    return nodeId ? `#/skills?node=${encodeURIComponent(nodeId)}` : '#/skills';
  }
</script>

<PageHeader
  eyebrow="Today's desk"
  title="Study."
  lede="A read-only proposal for today: open skill problems first, with the review backlog alongside for planning."
>
  <button class="btn btn-secondary" type="button" onclick={load} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <a class="btn btn-secondary" href="#/skills">
    <Icon name="award" size={15} />
    Skill tree
  </a>
  <a class="btn btn-primary" href="#/review">
    <Icon name="play" size={15} />
    Open Review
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

{#if loading && !plan}
  <div class="stack">
    <div class="skeleton" style="height:5rem"></div>
    <div class="grid grid-4">
      {#each [0, 1, 2, 3] as slot (slot)}
        <div class="skeleton" style="height:7.5rem"></div>
      {/each}
    </div>
    <div class="skeleton" style="height:20rem"></div>
  </div>
{:else if !plan}
  <div class="panel">
    <EmptyState
      title="The day plan is not available yet."
      description="Study needs the scheduler and skill tree to propose slots. Nothing is changed here — you can still open Review or try again."
      icon="book"
    >
      <div class="row" style="justify-content:center">
        <button class="btn btn-primary" type="button" onclick={load}>Try again</button>
        <a class="btn btn-secondary" href="#/review">Open Review</a>
      </div>
    </EmptyState>
  </div>
{:else}
  <div class="policy-note" role="note">
    <span class="policy-icon"><Icon name="check" size={16} /></span>
    <div>
      <strong>Solve slots are open right away. Reviews are optional.</strong>
      <p>{plan.policy.note}</p>
    </div>
    <div class="policy-badges">
      {#if plan.policy.solve_first}<span class="badge badge-accent">solve-first</span>{/if}
      {#if !plan.policy.reviews_required_before_solving}
        <span class="badge badge-sage">no review gate</span>
      {/if}
    </div>
  </div>

  <section class="panel filter-panel" aria-label="Day plan filters">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Filters</div>
        <h2 style="margin-top:.3rem">Shape the plan</h2>
      </div>
      <button class="btn btn-sm btn-ghost" type="button" onclick={resetFilters}>Reset</button>
    </div>
    <div class="panel-body filter-grid">
      <label class="field">
        <span class="label">Deck</span>
        <select class="select" bind:value={deckValue} onchange={onDeckChange}>
          <option value="">All decks</option>
          {#each decks.decks as deck (deck.id)}
            <option value={String(deck.id)}>{deck.name}</option>
          {/each}
        </select>
        <span class="hint">Review cards are scoped to this deck; solve suggestions are not.</span>
      </label>

      <div class="field">
        <span class="label">Tags</span>
        <input class="input" type="search" placeholder="Find a tag" bind:value={tagSearch} />
        <div class="tag-options">
          {#each filteredTags as tag (tag.name)}
            <button
              class="chip tag-option"
              type="button"
              aria-pressed="false"
              onclick={() => toggleTag(tag.name)}
            >
              {tag.name}
              <span class="badge">{tag.card_count}</span>
            </button>
          {:else}
            <span class="hint">No matching tags in this deck.</span>
          {/each}
        </div>
      </div>

      <div class="field">
        <span class="label">Tag match</span>
        <div class="segmented" role="group" aria-label="Tag match">
          <button
            class="btn btn-sm"
            class:btn-secondary={tagMatch === 'all'}
            class:btn-ghost={tagMatch !== 'all'}
            type="button"
            aria-pressed={tagMatch === 'all'}
            onclick={() => setTagMatch('all')}
          >
            All tags
          </button>
          <button
            class="btn btn-sm"
            class:btn-secondary={tagMatch === 'any'}
            class:btn-ghost={tagMatch !== 'any'}
            type="button"
            aria-pressed={tagMatch === 'any'}
            onclick={() => setTagMatch('any')}
          >
            Any tag
          </button>
        </div>
        {#if selectedTags.length}
          <div class="chip-row">
            {#each selectedTags as name (name)}
              <button
                class="chip selected-tag"
                type="button"
                aria-label={`Remove tag ${name}`}
                onclick={() => toggleTag(name)}
              >
                {name}
                <Icon name="x" size={12} />
              </button>
            {/each}
          </div>
        {:else}
          <span class="hint">No tag filter selected.</span>
        {/if}
      </div>
    </div>
    <div class="panel-footer">
      <span class="hint mono">
        Generated {formatRelative(plan.generated_at)} · {formatDateTime(plan.generated_at)}
      </span>
    </div>
  </section>

  <div class="grid grid-4 plan-stats" aria-label="Day plan summary">
    <StatCard
      label="Review backlog"
      value={plan.reviews.backlog}
      detail="Informational only — never a gate"
      icon="layers"
      tone="amber"
    />
    <StatCard
      label="Solve suggestions"
      value={solveEntries.length}
      detail={`${plural(plan.skills.available_nodes, 'open node')}`}
      icon="book"
      tone="accent"
    />
    <StatCard
      label="Planned slots"
      value={proposal.length}
      detail={`Up to ${plan.max_cards} review cards`}
      icon="clock"
    />
    <StatCard
      label="Deck filter"
      value={plan.deck_id === null ? 'All' : decks.nameOf(plan.deck_id)}
      detail={plan.tags?.length ? plan.tags.join(', ') : 'No tag filter'}
      icon="database"
    />
  </div>

  <div class="plan-grid">
    <section class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Solve now</div>
          <h2 style="margin-top:.3rem">Gate-critical problems</h2>
          <p class="panel-sub">Available immediately; clearing reviews is not a prerequisite.</p>
        </div>
        <a class="btn btn-sm btn-ghost" href="#/skills">
          Skill tree
          <Icon name="arrow-right" size={14} />
        </a>
      </div>
      <div class="panel-body tight">
        {#if solveEntries.length === 0}
          <p class="muted empty-copy">No open problem is gate-critical right now.</p>
        {:else}
          {#each solveEntries as entry, index (entry.problem_id ?? index)}
            <article class="slot solve-slot">
              <div class="slot-top">
                <span class="badge badge-accent">Solve {index + 1}</span>
                {#if entry.stars}<span class="badge badge-amber">★ {entry.stars}</span>{/if}
                {#if entry.descendants}
                  <span class="badge">{plural(entry.descendants, 'downstream node')}</span>
                {/if}
              </div>
              <h3>{entry.node_name ?? 'Skill node'}</h3>
              {#if entry.statement}
                <p class="statement">{truncate(entry.statement, 180)}</p>
              {/if}
              <div class="slot-meta">
                <span class="mono">{entry.problem_id ?? '—'}</span>
                <a class="btn btn-sm btn-secondary" href={skillHref(entry.node_id)}>
                  View node
                  <Icon name="arrow-right" size={13} />
                </a>
              </div>
            </article>
          {/each}
        {/if}
      </div>
    </section>

    <section class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Review</div>
          <h2 style="margin-top:.3rem">Optional backlog</h2>
          <p class="panel-sub">Shown for planning; solving is never locked behind this queue.</p>
        </div>
        <a class="btn btn-sm btn-secondary" href="#/review">
          <Icon name="play" size={13} />
          Open Review
        </a>
      </div>
      <div class="panel-body tight">
        {#if reviewEntries.length === 0}
          <p class="muted empty-copy">No review cards due in this slice of the collection.</p>
        {:else}
          {#each reviewEntries as entry (entry.card_id ?? entry.position)}
            <div class="review-row">
              <span class="rank mono">{String(entry.position ?? '—').padStart(2, '0')}</span>
              <span>Card {entry.card_id ?? '—'}</span>
              <span class="badge">optional</span>
            </div>
          {/each}
        {/if}
      </div>
      <div class="panel-footer">
        <a class="btn btn-secondary" href="#/review">
          <Icon name="layers" size={15} />
          Review when you want
        </a>
      </div>
    </section>
  </div>

  <section class="panel order-panel">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Today's order</div>
        <h2 style="margin-top:.3rem">A suggestion, not a rule</h2>
      </div>
      <span class="badge badge-sage">solve slots first</span>
    </div>
    <div class="panel-body tight">
      {#if proposal.length === 0}
        <p class="muted empty-copy">Nothing proposed for these filters. Adjust them or browse the skill tree.</p>
      {:else}
        {#each proposal as entry, index (index)}
          <div class="order-row">
            <span class="order-index mono">{String(index + 1).padStart(2, '0')}</span>
            {#if entry.kind === 'solve'}
              <span class="badge badge-accent">Solve</span>
              <span class="order-label">{entry.node_name ?? 'Skill problem'}</span>
              <a class="btn btn-sm btn-ghost" href={skillHref(entry.node_id)}>Open node</a>
            {:else}
              <span class="badge">Review · optional</span>
              <span class="order-label">Card {entry.card_id ?? '—'}</span>
              <a class="btn btn-sm btn-ghost" href="#/review">Go to Review</a>
            {/if}
          </div>
        {/each}
      {/if}
    </div>
  </section>
{/if}

<style>
  .policy-note {
    display: flex;
    align-items: flex-start;
    gap: 0.9rem;
    margin-bottom: 1rem;
    padding: 1rem 1.15rem;
    border: 1px solid rgb(var(--sage) / 0.24);
    border-radius: 0.9rem;
    background: rgb(var(--sage) / 0.07);
  }

  .policy-icon {
    display: grid;
    flex: 0 0 auto;
    place-items: center;
    width: 1.8rem;
    height: 1.8rem;
    border-radius: 50%;
    color: rgb(var(--sage));
    background: rgb(var(--surface));
  }

  .policy-note p {
    margin-top: 0.2rem;
    color: rgb(var(--muted));
    font-size: 0.78rem;
  }

  .policy-badges {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
    margin-left: auto;
  }

  .filter-panel {
    margin-bottom: 1rem;
  }

  .filter-grid {
    display: grid;
    grid-template-columns: minmax(12rem, 0.8fr) minmax(0, 1.4fr) minmax(12rem, 0.8fr);
    gap: 1.2rem;
  }

  .tag-options,
  .chip-row {
    display: flex;
    flex-wrap: wrap;
    gap: 0.4rem;
    max-height: 7.5rem;
    overflow-y: auto;
  }

  .tag-option,
  .selected-tag {
    cursor: pointer;
  }

  .selected-tag {
    border-color: rgb(var(--accent) / 0.4);
    color: rgb(var(--accent));
  }

  .segmented {
    display: flex;
    gap: 0.35rem;
  }

  .plan-stats {
    margin-bottom: 1rem;
  }

  .plan-grid {
    display: grid;
    grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr);
    gap: 1rem;
    margin-bottom: 1rem;
  }

  .panel-sub {
    margin-top: 0.35rem;
    color: rgb(var(--muted));
    font-size: 0.74rem;
  }

  .empty-copy {
    padding: 1rem 0;
  }

  .slot {
    padding: 0.85rem 0.15rem;
    border-bottom: 1px solid rgb(var(--line) / 0.55);
  }

  .slot:last-child {
    border-bottom: 0;
  }

  .slot-top {
    display: flex;
    flex-wrap: wrap;
    gap: 0.4rem;
  }

  .slot h3 {
    margin-top: 0.5rem;
    font-size: 1.05rem;
  }

  .statement {
    margin-top: 0.3rem;
    color: rgb(var(--muted));
    font-size: 0.78rem;
    line-height: 1.5;
  }

  .slot-meta {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.8rem;
    margin-top: 0.7rem;
  }

  .slot-meta .mono {
    overflow: hidden;
    color: rgb(var(--muted));
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .review-row,
  .order-row {
    display: flex;
    align-items: center;
    gap: 0.7rem;
    padding: 0.6rem 0.15rem;
    border-bottom: 1px solid rgb(var(--line) / 0.55);
    font-size: 0.79rem;
  }

  .review-row:last-child,
  .order-row:last-child {
    border-bottom: 0;
  }

  .rank,
  .order-index {
    color: rgb(var(--muted));
    font-size: 0.62rem;
  }

  .order-label {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  @media (max-width: 1000px) {
    .filter-grid,
    .plan-grid {
      grid-template-columns: minmax(0, 1fr);
    }
  }

  @media (max-width: 700px) {
    .policy-badges {
      margin-left: 0;
    }
  }
</style>
