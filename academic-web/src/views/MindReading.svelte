<script lang="ts">
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import MindTabs from '../lib/components/MindTabs.svelte';
  import { api, errorMessage } from '../lib/api';
  import {
    READING_KINDS,
    READING_STATUSES,
    progressLabel,
    progressPercent,
    ratingLabel,
    readingKindLabel,
    readingStatusLabel,
    statusBadgeClass,
  } from '../lib/mind';
  import type { ReadingItem, ReadingItemInput, ReadingKind, ReadingStatus } from '../lib/types';

  let kindFilter = $state('');
  let statusFilter = $state('');
  let q = $state('');
  let items = $state<ReadingItem[]>([]);
  let loading = $state(true);
  let error = $state('');
  let busy = $state<string | null>(null);
  let reloadToken = $state(0);

  let newKind = $state<ReadingKind>('book');
  let newTitle = $state('');
  let newCreator = $state('');
  let newStatus = $state<ReadingStatus>('planned');

  const readingCount = $derived(items.filter((item) => item.status === 'reading').length);
  const plannedCount = $derived(items.filter((item) => item.status === 'planned').length);
  const finishedCount = $derived(items.filter((item) => item.status === 'finished').length);

  function optionalNumber(value: string): number | null {
    if (!value.trim()) return null;
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }

  async function load(): Promise<void> {
    loading = true;
    error = '';
    try {
      const result = await api.listReading({
        kind: kindFilter || undefined,
        status: statusFilter || undefined,
        q: q || undefined,
      });
      items = result.items ?? [];
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      loading = false;
    }
  }

  async function add(): Promise<void> {
    if (!newTitle.trim()) return;
    busy = 'add';
    error = '';
    try {
      await api.createReading({
        kind: newKind,
        title: newTitle.trim(),
        creator: newCreator.trim() || null,
        status: newStatus,
      });
      newTitle = '';
      newCreator = '';
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function patch(item: ReadingItem, input: Partial<ReadingItemInput>): Promise<void> {
    busy = `edit-${item.id}`;
    error = '';
    try {
      Object.assign(item, await api.updateReading(item.id, input));
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function remove(item: ReadingItem): Promise<void> {
    busy = `delete-${item.id}`;
    error = '';
    try {
      await api.deleteReading(item.id);
      items = items.filter((row) => row.id !== item.id);
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  $effect(() => {
    void reloadToken;
    void kindFilter;
    void statusFilter;
    void q;
    void load();
  });
</script>

<PageHeader
  eyebrow="Mysl · Mind"
  title="Čtení."
  lede="Books, papers, courses and podcasts — one queue with status, progress and ratings."
>
  <button class="btn btn-secondary" type="button" onclick={() => (reloadToken += 1)} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <a class="btn btn-primary" href="#/mind">
    <Icon name="book" size={15} />
    Přehled
  </a>
</PageHeader>

<MindTabs />

{#if error}
  <div class="alert alert-error" role="alert" style="margin-bottom:1rem">
    <Icon name="alert" size={17} />
    <span>{error}</span>
    <button class="btn btn-sm btn-ghost" style="margin-left:auto" type="button" onclick={() => (reloadToken += 1)}>
      Retry
    </button>
  </div>
{/if}

<section class="grid grid-3 facts" aria-label="Reading totals">
  <div class="panel fact"><div class="eyebrow">Položky · Items</div><strong>{items.length}</strong></div>
  <div class="panel fact"><div class="eyebrow">Čtu · Reading</div><strong>{readingCount}</strong></div>
  <div class="panel fact"><div class="eyebrow">Plánované · Planned</div><strong>{plannedCount}</strong> <span class="muted">· {finishedCount} finished</span></div>
</section>

<div class="reading-grid">
  <section class="panel" aria-label="Quick add reading item">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Quick add</div>
        <h2 style="margin-top:.3rem">Nová položka · New item</h2>
      </div>
    </div>
    <div class="panel-body">
      <div class="inline-form">
        <input
          class="input"
          type="text"
          aria-label="Reading title"
          placeholder="Název · Title…"
          bind:value={newTitle}
          onkeydown={(event) => {
            if (event.key === 'Enter') void add();
          }}
        />
      </div>
      <div class="inline-form">
        <select class="select compact" aria-label="Reading kind" bind:value={newKind}>
          {#each READING_KINDS as kind (kind)}<option value={kind}>{readingKindLabel(kind)}</option>{/each}
        </select>
        <select class="select compact" aria-label="Reading status" bind:value={newStatus}>
          {#each READING_STATUSES as status (status)}<option value={status}>{readingStatusLabel(status)}</option>{/each}
        </select>
      </div>
      <div class="inline-form">
        <input
          class="input"
          type="text"
          aria-label="Creator or author"
          placeholder="Autor · Creator"
          bind:value={newCreator}
          onkeydown={(event) => {
            if (event.key === 'Enter') void add();
          }}
        />
      </div>
      <button class="btn btn-primary btn-sm" type="button" disabled={busy === 'add' || !newTitle.trim()} onclick={() => void add()}>
        <Icon name="plus" size={14} />
        Přidat · Add
      </button>
    </div>
  </section>

  <section class="panel" aria-label="Reading filters">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Filtry · Filters</div>
        <h2 style="margin-top:.3rem">Fronta · Queue</h2>
      </div>
    </div>
    <div class="panel-body">
      <div class="inline-form">
        <select class="select" aria-label="Kind filter" bind:value={kindFilter}>
          <option value="">Všechny druhy · All kinds</option>
          {#each READING_KINDS as kind (kind)}<option value={kind}>{readingKindLabel(kind)}</option>{/each}
        </select>
        <select class="select compact" aria-label="Status filter" bind:value={statusFilter}>
          <option value="">Všechny stavy · All statuses</option>
          {#each READING_STATUSES as status (status)}<option value={status}>{readingStatusLabel(status)}</option>{/each}
        </select>
      </div>
      <div class="inline-form">
        <input class="input" type="search" aria-label="Search reading items" placeholder="Hledat · Search…" bind:value={q} />
      </div>
      <p class="hint">Status, progress and rating are editable directly in the table.</p>
    </div>
  </section>
</div>

<section class="panel" aria-label="Reading items">
  <div class="panel-header">
    <div>
      <div class="eyebrow">Seznam · List</div>
      <h2 style="margin-top:.3rem">Čtenářský deník · {items.length}</h2>
    </div>
    <span class="badge badge-accent">{readingCount} reading</span>
  </div>
  <div class="panel-body tight">
    {#if loading}
      <div class="skeleton" style="height:14rem"></div>
    {:else if items.length === 0}
      <p class="muted" style="padding:1rem 0">No reading items match these filters.</p>
    {:else}
      <div class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th>Title</th><th>Kind</th><th>Status</th><th>Progress</th>
              <th>Rating</th><th>Dates</th><th></th>
            </tr>
          </thead>
          <tbody>
            {#each items as item (item.id)}
              <tr>
                <td>
                  <strong>{item.title}</strong>
                  {#if item.creator}<span class="muted"> · {item.creator}</span>{/if}
                  {#if item.notes}<div class="muted small">{item.notes}</div>{/if}
                </td>
                <td><span class="badge">{readingKindLabel(item.kind)}</span></td>
                <td>
                  <div class="status-cell">
                    <select
                      class="select compact"
                      aria-label={`Status for ${item.title}`}
                      value={item.status}
                      disabled={busy === `edit-${item.id}`}
                      onchange={(event) => void patch(item, { status: event.currentTarget.value })}
                    >
                      {#each READING_STATUSES as status (status)}<option value={status}>{readingStatusLabel(status)}</option>{/each}
                    </select>
                    <span class={statusBadgeClass(item.status)}>{readingStatusLabel(item.status)}</span>
                  </div>
                </td>
                <td>
                  <div class="progress-cell">
                    <div class="bar-track" aria-hidden="true">
                      <div class="bar-fill" style:width={`${progressPercent(item.progress_pct)}%`}></div>
                    </div>
                    <input
                      class="input mini"
                      type="number"
                      min="0"
                      max="100"
                      aria-label={`Progress for ${item.title}`}
                      value={item.progress_pct ?? 0}
                      disabled={busy === `edit-${item.id}`}
                      onchange={(event) => void patch(item, { progress_pct: progressPercent(Number(event.currentTarget.value)) })}
                    />
                    <span class="mono small">{progressLabel(item.progress_pct)}</span>
                  </div>
                </td>
                <td>
                  <div class="rating-cell">
                    <input
                      class="input mini"
                      type="number"
                      min="0"
                      max="5"
                      step="0.5"
                      aria-label={`Rating for ${item.title}`}
                      value={item.rating ?? ''}
                      disabled={busy === `edit-${item.id}`}
                      onchange={(event) => void patch(item, { rating: optionalNumber(event.currentTarget.value) })}
                    />
                    <span class="muted small">{ratingLabel(item.rating)}</span>
                  </div>
                </td>
                <td class="mono dates">
                  {item.started_on ?? '—'} → {item.finished_on ?? '—'}
                </td>
                <td class="actions">
                  <button
                    class="btn btn-sm btn-ghost"
                    type="button"
                    disabled={busy === `delete-${item.id}`}
                    onclick={() => void remove(item)}
                  >
                    <Icon name="trash" size={13} />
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

<style>
  .facts {
    margin-bottom: 1rem;
  }

  .fact {
    display: flex;
    align-items: baseline;
    gap: 0.5rem;
    padding: 0.9rem 1.1rem;
  }

  .fact strong {
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1.5rem;
    font-weight: 500;
  }

  .fact .muted {
    font-size: 0.66rem;
  }

  .reading-grid {
    display: grid;
    grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr);
    gap: 1rem;
    align-items: start;
    margin-bottom: 1rem;
  }

  .inline-form {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.5rem;
    margin-bottom: 0.55rem;
  }

  .inline-form .input:first-child,
  .inline-form .select:first-child {
    flex: 1;
    min-width: 0;
  }

  .inline-form .compact {
    width: 11rem;
  }

  .hint,
  .small {
    font-size: 0.66rem;
  }

  .hint {
    color: rgb(var(--muted));
  }

  .status-cell,
  .progress-cell,
  .rating-cell {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    min-width: 6rem;
  }

  .select.compact {
    width: 100%;
  }

  .input.mini {
    width: 4.5rem;
  }

  .bar-track {
    height: 0.32rem;
    overflow: hidden;
    border-radius: 99px;
    background: rgb(var(--line) / 0.5);
  }

  .bar-fill {
    height: 100%;
    min-width: 2px;
    border-radius: inherit;
    background: rgb(var(--accent) / 0.6);
  }

  .dates {
    font-size: 0.62rem;
    white-space: nowrap;
  }

  .actions {
    display: flex;
    gap: 0.25rem;
    white-space: nowrap;
  }

  @media (max-width: 1100px) {
    .reading-grid {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
