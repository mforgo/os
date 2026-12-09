<script lang="ts">
  import EmptyState from '../lib/components/EmptyState.svelte';
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import Spinner from '../lib/components/Spinner.svelte';
  import { api, errorMessage } from '../lib/api';
  import { entityRoute } from '../lib/search';
  import type { SearchResult } from '../lib/types';

  let query = $state('');
  let submitted = $state('');
  let loading = $state(false);
  let error = $state('');
  let results = $state<SearchResult[]>([]);

  async function runSearch(): Promise<void> {
    const q = query.trim();
    if (!q) {
      submitted = '';
      results = [];
      error = '';
      return;
    }
    loading = true;
    error = '';
    submitted = q;
    results = [];
    try {
      const data = await api.search(q);
      results = Array.isArray(data?.results) ? data.results : [];
    } catch (err) {
      error = errorMessage(err);
    } finally {
      loading = false;
    }
  }

  function onSubmit(event: SubmitEvent): void {
    event.preventDefault();
    void runSearch();
  }

  function keyOf(result: SearchResult, index: number): string {
    return `${result.entity_type}:${result.entity_id}:${index}`;
  }
</script>

{#snippet resultBody(result: SearchResult)}
  <span class="badge">{result.entity_type}</span>
  <div class="result-main">
    <strong>{result.title}</strong>
    {#if result.body}
      <p class="muted snippet">{result.body}</p>
    {/if}
  </div>
{/snippet}

<PageHeader
  eyebrow="System · Hledání"
  title="Hledání · Search."
  lede="Full-text search over captured items. Diacritics are folded, so 'naucit' finds 'naučit'. Journal bodies are NOT indexed — use the journal view for those. Read-only."
/>

<section class="panel search-panel" aria-label="Full-text search">
  <form class="search-form" onsubmit={onSubmit}>
    <label class="search-field">
      <span>Hledaný výraz · Query</span>
      <input
        class="input"
        type="text"
        inputmode="search"
        bind:value={query}
        aria-label="Search everything"
        placeholder="Např. naučit se, judo, daň…"
      />
    </label>
    <button class="btn btn-primary" type="submit" disabled={loading}>
      {#if loading}
        <Spinner size={14} label="Searching" />
        Hledání…
      {:else}
        <Icon name="search" size={15} />
        Search · Hledat
      {/if}
    </button>
  </form>

  {#if error}
    <div class="alert alert-error" role="alert">
      <Icon name="alert" size={17} />
      <span>{error}</span>
    </div>
  {/if}

  {#if loading}
    <div class="skeleton" style="height:8rem"></div>
  {:else if !submitted}
    <p class="muted hint" role="status">
      Zadejte výraz a stiskněte Enter · Enter a query and press Search.
    </p>
  {:else if results.length === 0}
    <EmptyState
      title="Nic nenalezeno · No results"
      description={`Žádné záznamy pro „${submitted}“. Zkuste kratší výraz. · No indexed items matched “${submitted}”. Try a shorter query.`}
      icon="search"
    />
  {:else}
    <div class="result-head">
      <span class="badge badge-accent">{results.length} výsledků · results</span>
      <span class="muted">pro · for “{submitted}”</span>
    </div>
    <ul class="result-list">
      {#each results as result, index (keyOf(result, index))}
        {@const route = entityRoute(result.entity_type)}
        <li class="result-row" class:linked={route !== null}>
          {#if route}
            <a class="result-link" href={route}>
              {@render resultBody(result)}
              <Icon name="arrow-right" size={15} />
            </a>
          {:else}
            <div class="result-static">
              {@render resultBody(result)}
            </div>
          {/if}
        </li>
      {/each}
    </ul>
    <p class="muted footnote">
      Neznámé typy záznamů jsou jen označeny · Unknown entity types are shown as badges only.
    </p>
  {/if}
</section>

<style>
  .search-panel {
    padding: 1.1rem 1.25rem 0.6rem;
  }

  .search-form {
    display: flex;
    align-items: flex-end;
    gap: 0.75rem;
    margin-bottom: 1rem;
  }

  .search-field {
    display: flex;
    flex: 1;
    flex-direction: column;
    gap: 0.35rem;
    min-width: 0;
  }

  .search-field span {
    font-size: 0.68rem;
    letter-spacing: 0.03em;
  }

  .search-form :global(.btn) {
    flex: 0 0 auto;
  }

  .hint {
    padding: 1rem 0 1.4rem;
    font-size: 0.75rem;
  }

  .result-head {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    padding: 0.25rem 0 0.75rem;
    font-size: 0.7rem;
  }

  .result-list {
    margin: 0;
    padding: 0;
    list-style: none;
  }

  .result-row {
    border-top: 1px solid rgb(var(--line) / 0.7);
  }

  .result-row.linked:hover {
    background: rgb(var(--accent-soft));
  }

  .result-link,
  .result-static {
    display: flex;
    align-items: flex-start;
    gap: 0.75rem;
    padding: 0.85rem 0.5rem;
    color: inherit;
    text-decoration: none;
  }

  .result-link :global(svg) {
    flex: 0 0 auto;
    margin-top: 0.15rem;
    color: rgb(var(--muted));
  }

  .result-main {
    flex: 1;
    min-width: 0;
  }

  .result-main strong {
    font-size: 0.85rem;
    font-weight: 570;
  }

  .snippet {
    margin: 0.25rem 0 0;
    font-size: 0.72rem;
    line-height: 1.5;
    overflow-wrap: anywhere;
  }

  .footnote {
    padding: 0.75rem 0 0.4rem;
    font-size: 0.62rem;
  }
</style>
