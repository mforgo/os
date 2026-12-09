<script lang="ts">
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import MindTabs from '../lib/components/MindTabs.svelte';
  import RichText from '../lib/components/RichText.svelte';
  import { api, errorMessage } from '../lib/api';
  import { journalMarkdownToHtml } from '../lib/mind';
  import type { JournalDetail, JournalEntry } from '../lib/types';

  let from = $state('');
  let to = $state('');
  let entries = $state<JournalEntry[]>([]);
  let selectedDate = $state<string | null>(null);
  let detail = $state<JournalDetail | null>(null);
  let loading = $state(true);
  let detailLoading = $state(false);
  let reindexing = $state(false);
  let error = $state('');
  let notice = $state('');
  let reloadToken = $state(0);

  const sortedEntries = $derived([...entries].sort((a, b) => b.date.localeCompare(a.date)));
  const detailHtml = $derived(journalMarkdownToHtml(detail?.content ?? ''));
  const frontmatter = $derived(
    Object.entries(detail?.frontmatter ?? {}).filter(
      ([, value]) => value !== null && value !== undefined && value !== '',
    ),
  );

  function frontmatterText(value: string | string[] | number | null | undefined): string {
    if (Array.isArray(value)) return value.join(', ');
    if (value === null || value === undefined) return '—';
    return String(value);
  }

  async function load(): Promise<void> {
    loading = true;
    error = '';
    try {
      const result = await api.listJournal(from || undefined, to || undefined);
      entries = result.entries ?? [];
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      loading = false;
    }
  }

  async function selectEntry(entry: JournalEntry): Promise<void> {
    selectedDate = entry.date;
    detailLoading = true;
    error = '';
    try {
      detail = await api.getJournalEntry(entry.date);
    } catch (failure) {
      detail = null;
      error = errorMessage(failure);
    } finally {
      detailLoading = false;
    }
  }

  async function reindex(): Promise<void> {
    reindexing = true;
    error = '';
    notice = '';
    try {
      const result = await api.reindexJournal();
      notice = `Indexed ${result.indexed} · removed ${result.removed}${result.warnings.length ? ` · ${result.warnings.length} warnings` : ''}`;
      if (result.warnings.length > 0) error = result.warnings.join(' · ');
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      reindexing = false;
    }
  }

  $effect(() => {
    void reloadToken;
    void from;
    void to;
    void load();
  });
</script>

<PageHeader
  eyebrow="Mysl · Mind"
  title="Deník."
  lede="The index is metadata only — the markdown file in your Obsidian vault stays the source of truth."
>
  <button class="btn btn-secondary" type="button" onclick={() => (reloadToken += 1)} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <button class="btn btn-primary" type="button" onclick={() => void reindex()} disabled={reindexing}>
    <Icon name="database" size={15} />
    Reindex
  </button>
</PageHeader>

<MindTabs />

{#if error}
  <div class="alert alert-error" role="alert" style="margin-bottom:1rem">
    <Icon name="alert" size={17} />
    <span>{error}</span>
  </div>
{/if}
{#if notice}
  <div class="alert alert-success" role="status" style="margin-bottom:1rem">
    <Icon name="check" size={17} />
    <span>{notice}</span>
  </div>
{/if}

<section class="panel" aria-label="Journal filters">
  <div class="panel-body filters">
    <span class="eyebrow">Filtr · Range</span>
    <input class="input date" type="date" aria-label="From date" bind:value={from} />
    <span class="muted">–</span>
    <input class="input date" type="date" aria-label="To date" bind:value={to} />
    <span class="hint">{sortedEntries.length} entries indexed</span>
  </div>
</section>

<div class="journal-grid">
  <section class="panel" aria-label="Journal entries">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Záznamy · Entries</div>
        <h2 style="margin-top:.3rem">Deník · {sortedEntries.length}</h2>
      </div>
    </div>
    <div class="panel-body tight">
      {#if loading}
        <div class="skeleton" style="height:14rem"></div>
      {:else if sortedEntries.length === 0}
        <p class="muted" style="padding:1rem 0">No indexed entries. Run Reindex after writing a daily note.</p>
      {:else}
        <div class="entry-list">
          {#each sortedEntries as entry (entry.date)}
            <button
              class="entry"
              class:selected={selectedDate === entry.date}
              type="button"
              onclick={() => void selectEntry(entry)}
            >
              <span class="mono entry-date">{entry.date}</span>
              <span class="entry-copy">
                <strong>{entry.title || entry.date}</strong>
                <span class="muted">{entry.word_count} words · {(entry.wins ?? []).length} wins</span>
              </span>
              <span class="entry-scores">
                <span class="badge">mood {entry.mood ?? '—'}</span>
                <span class="badge">energy {entry.energy ?? '—'}</span>
              </span>
            </button>
          {/each}
        </div>
      {/if}
    </div>
  </section>

  <section class="panel" aria-label="Journal entry detail">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Čtení · Reader</div>
        <h2 style="margin-top:.3rem">{detail?.title || selectedDate || 'Vyberte záznam'}</h2>
      </div>
      {#if detail?.written}
        <span class="badge badge-sage">{detail.word_count} words</span>
      {/if}
    </div>
    <div class="panel-body">
      {#if detailLoading}
        <div class="skeleton" style="height:16rem"></div>
      {:else if !detail}
        <p class="muted" style="padding:1rem 0">Select a date on the left to read its markdown.</p>
      {:else if !detail.written}
        <p class="muted" style="padding:1rem 0">No daily note is indexed for {detail.date}.</p>
      {:else}
        <div class="detail-meta">
          <span class="mono">{detail.date}</span>
          <span class="muted path">{detail.path}</span>
        </div>
        {#if frontmatter.length > 0}
          <div class="frontmatter">
            {#each frontmatter as [key, value] (key)}
              <span class="badge badge-accent">{key}: {frontmatterText(value)}</span>
            {/each}
          </div>
        {/if}
        {#if detailHtml}
          <div class="content">
            <RichText html={detailHtml} />
          </div>
        {:else}
          <p class="muted" style="padding:1rem 0">This entry has no body content.</p>
        {/if}
      {/if}
    </div>
  </section>
</div>

<style>
  .filters {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.65rem;
    padding: 0.9rem 1.15rem;
    margin-bottom: 1rem;
  }

  .filters .date {
    width: 11rem;
  }

  .filters .hint {
    margin-left: auto;
  }

  .journal-grid {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1.4fr);
    gap: 1rem;
    align-items: start;
  }

  .entry-list {
    display: flex;
    flex-direction: column;
  }

  .entry {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    width: 100%;
    padding: 0.6rem 0.5rem;
    border: 0;
    border-bottom: 1px solid rgb(var(--line) / 0.55);
    border-radius: 0.45rem;
    color: inherit;
    background: transparent;
    cursor: pointer;
    text-align: left;
  }

  .entry:last-child {
    border-bottom: 0;
  }

  .entry:hover {
    background: rgb(var(--surface));
  }

  .entry.selected {
    background: rgb(var(--accent-soft));
  }

  .entry-date {
    color: rgb(var(--muted));
    font-size: 0.62rem;
    white-space: nowrap;
  }

  .entry-copy {
    display: flex;
    flex: 1;
    flex-direction: column;
    min-width: 0;
    gap: 0.1rem;
  }

  .entry-copy strong {
    overflow: hidden;
    font-size: 0.76rem;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .entry-copy .muted {
    font-size: 0.62rem;
  }

  .entry-scores {
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    gap: 0.15rem;
  }

  .entry-scores .badge {
    font-size: 0.55rem;
  }

  .detail-meta {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem 0.9rem;
    padding-bottom: 0.6rem;
    font-size: 0.7rem;
  }

  .detail-meta .path {
    overflow-wrap: anywhere;
    font-size: 0.65rem;
  }

  .frontmatter {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
    padding-bottom: 0.8rem;
    margin-bottom: 0.8rem;
    border-bottom: 1px solid rgb(var(--line) / 0.6);
  }

  .content {
    max-height: 34rem;
    overflow: auto;
    padding-right: 0.4rem;
  }

  @media (max-width: 1100px) {
    .journal-grid {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
