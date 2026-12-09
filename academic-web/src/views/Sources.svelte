<script lang="ts">
  import { onMount } from 'svelte';
  import EmptyState from '../lib/components/EmptyState.svelte';
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import Spinner from '../lib/components/Spinner.svelte';
  import { ApiError, api, errorMessage } from '../lib/api';
  import {
    counterSummary,
    relativeSyncLabel,
    sourceStatusBadgeClass,
    sourceStatusTone,
  } from '../lib/sources';
  import type { IntegrationSource, SourceSyncResult } from '../lib/types';

  let sources = $state<IntegrationSource[]>([]);
  let loading = $state(true);
  let error = $state('');

  let toggling = $state<Set<string>>(new Set());
  let syncing = $state<Set<string>>(new Set());
  let toggleErrors = $state<Record<string, string>>({});
  let syncErrors = $state<Record<string, string>>({});
  let results = $state<Record<string, SourceSyncResult | null>>({});

  const enabledCount = $derived(sources.filter((source) => source.enabled).length);
  const problemCount = $derived(
    sources.filter((source) => sourceStatusTone(source.status) === 'bad').length,
  );

  function keyOf(id: number | string): string {
    return String(id);
  }

  function inlineError(err: unknown): string {
    if (err instanceof ApiError && err.code === 'source_disabled') {
      return 'Zdroj je vypnutý · Source disabled — enable it first.';
    }
    return errorMessage(err);
  }

  function withBusy(busy: Set<string>, id: string, active: boolean): Set<string> {
    const next = new Set(busy);
    if (active) next.add(id);
    else next.delete(id);
    return next;
  }

  async function load(): Promise<void> {
    loading = true;
    error = '';
    try {
      sources = (await api.listSources()).sources ?? [];
    } catch (err) {
      error = errorMessage(err);
    } finally {
      loading = false;
    }
  }

  async function toggleSource(source: IntegrationSource, enabled: boolean): Promise<void> {
    const id = keyOf(source.id);
    if (toggling.has(id)) return;
    toggling = withBusy(toggling, id, true);
    toggleErrors = { ...toggleErrors, [id]: '' };
    try {
      const updated = await api.updateSource(source.id, { enabled });
      sources = sources.map((item) => (keyOf(item.id) === id ? updated : item));
      if (!enabled) syncErrors = { ...syncErrors, [id]: '' };
    } catch (err) {
      toggleErrors = { ...toggleErrors, [id]: inlineError(err) };
    } finally {
      toggling = withBusy(toggling, id, false);
    }
  }

  async function syncNow(source: IntegrationSource): Promise<void> {
    const id = keyOf(source.id);
    if (syncing.has(id)) return;
    syncing = withBusy(syncing, id, true);
    syncErrors = { ...syncErrors, [id]: '' };
    results = { ...results, [id]: null };
    try {
      const result = await api.syncSource(source.id);
      results = { ...results, [id]: result };
      // Refresh status/last_sync_at/last_error, but keep the result if this fails.
      try {
        sources = (await api.listSources()).sources ?? [];
      } catch {
        // The sync result is still authoritative for this row.
      }
    } catch (err) {
      syncErrors = { ...syncErrors, [id]: inlineError(err) };
    } finally {
      syncing = withBusy(syncing, id, false);
    }
  }

  onMount(load);
</script>

<PageHeader
  eyebrow="System · Integrations"
  title="Integrace · Sources."
  lede="External sources are optional: when one fails, Today degrades gracefully with its own error and manual entry is always available. Kill switches below disable a source instantly; only env var names are shown, never secrets."
>
  <button class="btn btn-secondary" type="button" onclick={load} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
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

<section class="source-summary" aria-label="Integration overview">
  <div class="panel summary-tile">
    <span class="eyebrow">Sources · Zdroje</span>
    <strong>{sources.length}</strong>
    <span class="muted">registered</span>
  </div>
  <div class="panel summary-tile">
    <span class="eyebrow">Enabled · Zapnuté</span>
    <strong>{enabledCount}</strong>
    <span class="muted">kill switches on</span>
  </div>
  <div class="panel summary-tile">
    <span class="eyebrow">Needs attention · Pozor</span>
    <strong class:bad={problemCount > 0}>{problemCount}</strong>
    <span class="muted">last status error</span>
  </div>
</section>

<section class="panel" aria-label="Integration sources">
  <div class="panel-head">
    <div>
      <span class="eyebrow">meta.db · sources</span>
      <h2>Zdroje · Sources.</h2>
    </div>
    <span class="badge">{sources.length} registered</span>
  </div>

  {#if loading}
    <div class="skeleton" style="height:18rem"></div>
  {:else if sources.length === 0}
    <EmptyState
      title="No sources registered."
      description="Integration sources appear here once they are seeded in meta.db. Manual entry works without them."
      icon="link"
    />
  {:else}
    <div class="table-wrap">
      <table class="table">
        <thead>
          <tr>
            <th>Source · Zdroj</th>
            <th>Stav · Status</th>
            <th>Last sync</th>
            <th>Kill switch</th>
            <th class="num">Akce · Actions</th>
          </tr>
        </thead>
        {#each sources as source (source.id)}
          {@const id = keyOf(source.id)}
          {@const result = results[id]}
          <tbody>
            <tr>
              <td>
                <strong>{source.name}</strong>
                <div class="muted kind">{source.kind}</div>
              </td>
              <td>
                <span class={sourceStatusBadgeClass(source.status)}>{source.status || 'unknown'}</span>
              </td>
              <td class="mono sync-when">{relativeSyncLabel(source.last_sync_at)}</td>
              <td>
                <label class="check kill-switch">
                  <input
                    type="checkbox"
                    aria-label={`Enable ${source.name}`}
                    checked={source.enabled}
                    disabled={toggling.has(id)}
                    onchange={(event) => void toggleSource(source, event.currentTarget.checked)}
                  />
                  <span>{source.enabled ? 'Enabled' : 'Disabled'}</span>
                  {#if toggling.has(id)}<Spinner size={12} label="Updating source" />{/if}
                </label>
              </td>
              <td class="num">
                <button
                  class="btn btn-sm btn-secondary"
                  type="button"
                  disabled={syncing.has(id)}
                  onclick={() => void syncNow(source)}
                >
                  {#if syncing.has(id)}
                    <Spinner size={13} label="Syncing source" />
                    Syncing…
                  {:else}
                    <Icon name="refresh" size={13} />
                    Sync now
                  {/if}
                </button>
              </td>
            </tr>
            <tr class="detail-row">
              <td colspan="5">
                <div class="source-detail">
                  {#if source.last_error}
                    <p class="detail-error">
                      <Icon name="alert" size={13} />
                      <span><strong>Last error:</strong> {source.last_error}</span>
                    </p>
                  {/if}
                  {#if toggleErrors[id]}
                    <p class="detail-error" role="alert">
                      <Icon name="alert" size={13} />
                      <span>{toggleErrors[id]}</span>
                    </p>
                  {/if}
                  {#if syncErrors[id]}
                    <p class="detail-error" role="alert">
                      <Icon name="alert" size={13} />
                      <span><strong>Sync failed:</strong> {syncErrors[id]}</span>
                    </p>
                  {/if}
                  {#if result}
                    <p class="detail-result" role="status">
                      <Icon name={result.status === 'error' ? 'alert' : 'check'} size={13} />
                      <span>
                        <span class={sourceStatusBadgeClass(result.status)}>{result.status}</span>
                        {result.message || 'Sync finished.'}
                        {#if counterSummary(result.counters)}
                          <span class="counters">· {counterSummary(result.counters)}</span>
                        {:else}
                          <span class="muted">· no counters reported</span>
                        {/if}
                      </span>
                    </p>
                  {/if}
                  <p class="detail-hint">
                    <Icon name="history" size={13} />
                    <span><strong>Manual fallback:</strong> {source.manual_fallback || 'manual entry'}</span>
                  </p>
                  <p class="detail-hint">
                    <Icon name="shield" size={13} />
                    <span>
                      <strong>Env vars (names only):</strong>
                      <span class="mono">{source.config_hint || '—'}</span>
                    </span>
                  </p>
                </div>
              </td>
            </tr>
          </tbody>
        {/each}
      </table>
    </div>
    <p class="security-note">
      <Icon name="shield" size={13} />
      Secrets are configured on the server only. Never paste credentials into this UI or into chat.
    </p>
  {/if}
</section>

<style>
  .source-summary {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 1rem;
    margin-bottom: 1rem;
  }

  .panel-head h2 {
    margin-top: 0.12rem;
    font-size: 1.3rem;
  }

  .summary-tile {
    display: flex;
    flex-direction: column;
    padding: 1rem 1.1rem;
  }

  .summary-tile strong {
    margin-top: 0.3rem;
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1.7rem;
    font-weight: 540;
    line-height: 1;
  }

  .summary-tile .muted {
    margin-top: 0.25rem;
    font-size: 0.58rem;
  }

  .summary-tile strong.bad {
    color: rgb(var(--rose));
  }

  .kind {
    margin-top: 0.15rem;
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.6rem;
  }

  .sync-when {
    white-space: nowrap;
  }

  .kill-switch {
    gap: 0.4rem;
    font-size: 0.72rem;
    white-space: nowrap;
  }

  .kill-switch input {
    width: 0.9rem;
    height: 0.9rem;
  }

  .detail-row td {
    padding-top: 0;
    background: rgb(var(--surface) / 0.35);
  }

  .source-detail {
    display: flex;
    flex-direction: column;
    gap: 0.32rem;
    padding: 0.1rem 0 0.35rem;
  }

  .source-detail p {
    display: flex;
    align-items: flex-start;
    gap: 0.4rem;
    margin: 0;
    font-size: 0.68rem;
    line-height: 1.45;
  }

  .source-detail p :global(svg) {
    flex: 0 0 auto;
    margin-top: 0.1rem;
  }

  .detail-error {
    color: rgb(var(--rose));
  }

  .detail-result {
    color: rgb(var(--sage));
  }

  .detail-result .badge {
    margin-right: 0.35rem;
  }

  .counters {
    color: rgb(var(--ink));
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.62rem;
  }

  .detail-hint {
    color: rgb(var(--muted));
  }

  .detail-hint strong {
    font-weight: 550;
  }

  .security-note {
    display: flex;
    align-items: center;
    gap: 0.35rem;
    margin: 0.85rem 0 0;
    color: rgb(var(--muted));
    font-size: 0.58rem;
  }

  @media (max-width: 850px) {
    .source-summary {
      grid-template-columns: 1fr;
    }
  }
</style>
