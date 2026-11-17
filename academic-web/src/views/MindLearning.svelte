<script lang="ts">
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import MindTabs from '../lib/components/MindTabs.svelte';
  import { api, errorMessage } from '../lib/api';
  import {
    LEARNING_DOMAINS,
    LEARNING_STATUSES,
    learningDomainLabel,
    learningStatusLabel,
    statusBadgeClass,
  } from '../lib/mind';
  import type { LearningDomain, LearningTrack, LearningTrackInput } from '../lib/types';

  let domainFilter = $state('');
  let statusFilter = $state('');
  let tracks = $state<LearningTrack[]>([]);
  let loading = $state(true);
  let error = $state('');
  let busy = $state<string | null>(null);
  let reloadToken = $state(0);

  let newName = $state('');
  let newDomain = $state<LearningDomain>('language');
  let newDeck = $state('');
  let newArea = $state('');
  let newTarget = $state('');

  const activeCount = $derived(tracks.filter((track) => track.status === 'active').length);
  const pausedCount = $derived(tracks.filter((track) => track.status === 'paused').length);
  const doneCount = $derived(tracks.filter((track) => track.status === 'done').length);

  function optionalNumber(value: string): number | null {
    if (!value.trim()) return null;
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }

  function deckLabel(track: LearningTrack): string {
    if (track.deck_name) return track.deck_name;
    return track.deck_id ? `Deck #${track.deck_id}` : '—';
  }

  async function load(): Promise<void> {
    loading = true;
    error = '';
    try {
      const result = await api.listLearning({
        domain: domainFilter || undefined,
        status: statusFilter || undefined,
      });
      tracks = result.tracks ?? [];
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      loading = false;
    }
  }

  async function add(): Promise<void> {
    if (!newName.trim()) return;
    busy = 'add';
    error = '';
    try {
      await api.createLearning({
        name: newName.trim(),
        domain: newDomain,
        deck_id: optionalNumber(newDeck),
        area_id: optionalNumber(newArea),
        target_date: newTarget || null,
      });
      newName = '';
      newDeck = '';
      newArea = '';
      newTarget = '';
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function patch(track: LearningTrack, input: Partial<LearningTrackInput>): Promise<void> {
    busy = `edit-${track.id}`;
    error = '';
    try {
      Object.assign(track, await api.updateLearning(track.id, input));
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function remove(track: LearningTrack): Promise<void> {
    busy = `delete-${track.id}`;
    error = '';
    try {
      await api.deleteLearning(track.id);
      tracks = tracks.filter((row) => row.id !== track.id);
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  $effect(() => {
    void reloadToken;
    void domainFilter;
    void statusFilter;
    void load();
  });
</script>

<PageHeader
  eyebrow="Mysl · Mind"
  title="Učení."
  lede="Languages, certifications, math and quantum tracks — linked to your FSRS decks when useful."
>
  <button class="btn btn-secondary" type="button" onclick={() => (reloadToken += 1)} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <a class="btn btn-primary" href="#/mind">
    <Icon name="graduation" size={15} />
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

<section class="grid grid-3 facts" aria-label="Learning totals">
  <div class="panel fact"><div class="eyebrow">Stopy · Tracks</div><strong>{tracks.length}</strong></div>
  <div class="panel fact"><div class="eyebrow">Aktivní · Active</div><strong>{activeCount}</strong></div>
  <div class="panel fact"><div class="eyebrow">Pozastavené · Paused</div><strong>{pausedCount}</strong> <span class="muted">· {doneCount} done</span></div>
</section>

<div class="learning-grid">
  <section class="panel" aria-label="Quick add learning track">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Quick add</div>
        <h2 style="margin-top:.3rem">Nová stopa · New track</h2>
      </div>
    </div>
    <div class="panel-body">
      <div class="inline-form">
        <input
          class="input"
          type="text"
          aria-label="Learning track name"
          placeholder="Název · Name…"
          bind:value={newName}
          onkeydown={(event) => {
            if (event.key === 'Enter') void add();
          }}
        />
      </div>
      <div class="inline-form">
        <select class="select" aria-label="Learning domain" bind:value={newDomain}>
          {#each LEARNING_DOMAINS as domain (domain)}<option value={domain}>{learningDomainLabel(domain)}</option>{/each}
        </select>
        <input class="input short" type="number" aria-label="Deck id" placeholder="Deck ID" bind:value={newDeck} />
      </div>
      <div class="inline-form">
        <input class="input short" type="number" aria-label="Area id" placeholder="Area ID" bind:value={newArea} />
        <input class="input date" type="date" aria-label="Target date" bind:value={newTarget} />
      </div>
      <button class="btn btn-primary btn-sm" type="button" disabled={busy === 'add' || !newName.trim()} onclick={() => void add()}>
        <Icon name="plus" size={14} />
        Přidat · Add
      </button>
    </div>
  </section>

  <section class="panel" aria-label="Learning filters">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Filtry · Filters</div>
        <h2 style="margin-top:.3rem">Přehled · Overview</h2>
      </div>
    </div>
    <div class="panel-body">
      <div class="inline-form">
        <select class="select" aria-label="Domain filter" bind:value={domainFilter}>
          <option value="">Všechny domény · All domains</option>
          {#each LEARNING_DOMAINS as domain (domain)}<option value={domain}>{learningDomainLabel(domain)}</option>{/each}
        </select>
        <select class="select compact" aria-label="Status filter" bind:value={statusFilter}>
          <option value="">Všechny stavy · All statuses</option>
          {#each LEARNING_STATUSES as status (status)}<option value={status}>{learningStatusLabel(status)}</option>{/each}
        </select>
      </div>
      <p class="hint">Status is editable inline; a deck link is shown when present.</p>
    </div>
  </section>
</div>

<section class="panel" aria-label="Learning tracks">
  <div class="panel-header">
    <div>
      <div class="eyebrow">Seznam · List</div>
      <h2 style="margin-top:.3rem">Učební plán · {tracks.length}</h2>
    </div>
    <span class="badge badge-accent">{activeCount} active</span>
  </div>
  <div class="panel-body tight">
    {#if loading}
      <div class="skeleton" style="height:14rem"></div>
    {:else if tracks.length === 0}
      <p class="muted" style="padding:1rem 0">No learning tracks match these filters.</p>
    {:else}
      <div class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th>Name</th><th>Domain</th><th>Deck</th><th>Area</th>
              <th>Status</th><th>Target</th><th></th>
            </tr>
          </thead>
          <tbody>
            {#each tracks as track (track.id)}
              <tr>
                <td>
                  <strong>{track.name}</strong>
                  {#if track.notes}<div class="muted small">{track.notes}</div>{/if}
                </td>
                <td><span class="badge">{learningDomainLabel(track.domain)}</span></td>
                <td class="mono small">{deckLabel(track)}</td>
                <td class="mono small">{track.area_id ?? '—'}</td>
                <td>
                  <div class="status-cell">
                    <select
                      class="select compact"
                      aria-label={`Status for ${track.name}`}
                      value={track.status}
                      disabled={busy === `edit-${track.id}`}
                      onchange={(event) => void patch(track, { status: event.currentTarget.value })}
                    >
                      {#each LEARNING_STATUSES as status (status)}<option value={status}>{learningStatusLabel(status)}</option>{/each}
                    </select>
                    <span class={statusBadgeClass(track.status)}>{learningStatusLabel(track.status)}</span>
                  </div>
                </td>
                <td class="mono dates">{track.target_date ?? '—'}</td>
                <td class="actions">
                  <button
                    class="btn btn-sm btn-ghost"
                    type="button"
                    disabled={busy === `delete-${track.id}`}
                    onclick={() => void remove(track)}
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

  .learning-grid {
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

  .inline-form .short {
    width: 7rem;
  }

  .inline-form .date {
    width: 11rem;
  }

  .inline-form .compact {
    width: 10rem;
  }

  .hint,
  .small {
    font-size: 0.66rem;
  }

  .hint {
    color: rgb(var(--muted));
  }

  .status-cell {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    min-width: 9rem;
  }

  .select.compact {
    width: 100%;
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
    .learning-grid {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
