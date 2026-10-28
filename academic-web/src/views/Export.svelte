<script lang="ts">
  import { onMount } from 'svelte';
  import EmptyState from '../lib/components/EmptyState.svelte';
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import Spinner from '../lib/components/Spinner.svelte';
  import { api, errorMessage, exportEntries } from '../lib/api';
  import { formatBytes, formatDateTime, plural } from '../lib/format';
  import { toasts } from '../lib/stores/toasts.svelte';
  import type { ExportEntry } from '../lib/types';

  const SCOPES = [
    {
      id: 'fsrs',
      label: 'Cards, notes & reviews',
      description: 'Decks, notes, cards, FSRS state, review history, and parameters.',
      tag: 'JSON + CSV + SQLite',
      tone: 'accent',
    },
    {
      id: 'grades',
      label: 'Grades & submissions',
      description: 'SIS grades, attempts, and ReCodEx submissions with provenance.',
      tag: 'JSON + CSV + SQLite',
      tone: 'sage',
    },
    {
      id: 'jobs',
      label: 'Job history',
      description: 'Scheduled job definitions, runs, and recent structured logs.',
      tag: 'JSON + SQLite',
      tone: 'amber',
    },
    {
      id: 'meta',
      label: 'Metadata',
      description: 'Non-secret application metadata and configuration tables.',
      tag: 'JSON + SQLite',
      tone: 'ink',
    },
    {
      id: 'config',
      label: 'Feature flags',
      description: 'Runtime flags and non-secret configuration, rendered as JSON.',
      tag: 'JSON',
      tone: 'ink',
    },
    {
      id: 'vault:academic',
      label: 'Vault files',
      description: 'PDFs, diagrams, and notes from ~/Vault/AcademicOS.',
      tag: 'Files',
      tone: 'accent',
    },
  ] as const;

  type ScopeId = (typeof SCOPES)[number]['id'];
  const DEFAULT_SCOPES: ScopeId[] = ['fsrs', 'grades', 'jobs', 'meta', 'config'];

  let selected = $state<ScopeId[]>([...DEFAULT_SCOPES]);
  let entries = $state<ExportEntry[]>([]);
  let loading = $state(true);
  let creating = $state(false);
  let downloading = $state<string | null>(null);
  let error = $state('');
  let openId = $state<string | null>(null);
  let newestId = $state<string | null>(null);

  const totalSelected = $derived(selected.length);
  const selectedScopes = $derived(
    SCOPES.filter((scope) => selected.includes(scope.id)).map((scope) => scope.label),
  );

  function scopeMeta(id: string) {
    return SCOPES.find((scope) => scope.id === id);
  }

  function toggle(id: ScopeId): void {
    selected = selected.includes(id)
      ? selected.filter((item) => item !== id)
      : [...selected, id];
  }

  function selectAll(): void {
    selected = SCOPES.map((scope) => scope.id);
  }

  function selectCore(): void {
    selected = [...DEFAULT_SCOPES];
  }

  async function load(): Promise<void> {
    loading = true;
    error = '';
    try {
      entries = exportEntries(await api.listExports());
    } catch (err) {
      error = errorMessage(err);
    } finally {
      loading = false;
    }
  }

  async function create(): Promise<void> {
    if (selected.length === 0 || creating) return;
    creating = true;
    error = '';
    try {
      const created = await api.createExport([...selected]);
      newestId = created.export_id;
      openId = created.export_id;
      entries = exportEntries(await api.listExports());
      toasts.success('Export archive created.');
    } catch (err) {
      error = errorMessage(err);
    } finally {
      creating = false;
    }
  }

  async function download(exportId: string): Promise<void> {
    if (downloading) return;
    downloading = exportId;
    try {
      const { blob, filename } = await api.downloadExport(exportId);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = filename;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      toasts.success(`Downloading ${filename}.`);
    } catch (err) {
      toasts.error(errorMessage(err));
    } finally {
      downloading = null;
    }
  }

  function toggleManifest(id: string): void {
    openId = openId === id ? null : id;
  }

  onMount(load);
</script>

<PageHeader
  eyebrow="Portability"
  title="Export."
  lede="A sealed, checksummed snapshot of the parts of this workspace you choose. Nothing leaves the machine until you download it."
>
  <span class="archive-badge"><Icon name="shield" size={14} /> No secrets</span>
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

<div class="export-layout">
  <section class="panel builder-panel">
    <div class="panel-head">
      <div>
        <span class="eyebrow">New archive</span>
        <h2>Choose what to take.</h2>
      </div>
      <div class="select-actions">
        <button class="text-btn" type="button" onclick={selectCore}>Core</button>
        <span>·</span>
        <button class="text-btn" type="button" onclick={selectAll}>Everything</button>
      </div>
    </div>

    <div class="scope-list">
      {#each SCOPES as scope}
        {@const checked = selected.includes(scope.id)}
        <label class:checked class="scope-option">
          <input
            type="checkbox"
            checked={checked}
            onchange={() => toggle(scope.id)}
          />
          <span class="scope-check"><Icon name={checked ? 'check' : 'plus'} size={13} /></span>
          <span class="scope-copy">
            <span class="scope-title">
              <strong>{scope.label}</strong>
              <span class="scope-tag tone-{scope.tone}">{scope.tag}</span>
            </span>
            <span class="scope-description">{scope.description}</span>
          </span>
        </label>
      {/each}
    </div>

    <div class="build-foot">
      <div>
        <span class="eyebrow">Selection</span>
        <p>
          {#if totalSelected === 0}
            Pick at least one scope.
          {:else}
            {plural(totalSelected, 'scope')}: {selectedScopes.join(' · ')}
          {/if}
        </p>
      </div>
      <button
        class="btn btn-primary"
        type="button"
        onclick={create}
        disabled={selected.length === 0 || creating}
      >
        {#if creating}<Spinner size={14} />{:else}<Icon name="archive" size={15} />{/if}
        {creating ? 'Building archive…' : 'Create export'}
      </button>
    </div>

    <div class="format-note">
      <span class="format-icon"><Icon name="database" size={17} /></span>
      <p>
        Archives are <strong>tar.zst</strong>, with a <strong>manifest.json</strong> listing every
        member, its size, and SHA-256. SQLite databases are exported as both a consistent
        <code>.backup</code> and the raw image. Secrets and session keys are scrubbed.
      </p>
    </div>
  </section>

  <aside class="panel anatomy-panel">
    <span class="eyebrow">Inside the archive</span>
    <h2>What the manifest proves.</h2>
    <ul class="anatomy-list">
      <li>
        <span class="anatomy-num">01</span>
        <div>
          <strong>Scope truth</strong>
          <p>Only supported scopes appear as exported. Unavailable sources are listed separately.</p>
        </div>
      </li>
      <li>
        <span class="anatomy-num">02</span>
        <div>
          <strong>Checksums</strong>
          <p>Every archived member carries a SHA-256 digest and byte size.</p>
        </div>
      </li>
      <li>
        <span class="anatomy-num">03</span>
        <div>
          <strong>Schema versions</strong>
          <p>The manifest records the database schema used at export time.</p>
        </div>
      </li>
      <li>
        <span class="anatomy-num">04</span>
        <div>
          <strong>No secrets</strong>
          <p><code>includes_secrets</code> is always false. PINs, tokens, and session keys are absent.</p>
        </div>
      </li>
    </ul>
    <div class="command-note">
      <span class="mono">$ tar --zstd -xf archive.tar.zst</span>
      <span class="mono">$ sha256sum -c manifest.json</span>
    </div>
  </aside>
</div>

<section class="panel history-panel">
  <div class="panel-head">
    <div>
      <span class="eyebrow">On disk</span>
      <h2>Export history.</h2>
    </div>
    <span class="badge">{entries.length} archives</span>
  </div>

  {#if loading}
    <div class="stack">
      {#each [0, 1, 2] as slot (slot)}
        <div class="skeleton" style="height:4.3rem"></div>
      {/each}
    </div>
  {:else if entries.length === 0}
    <div class="empty-pad">
      <EmptyState
        title="No exports yet."
        description="Choose a few scopes and build the first archive. Exports are never deleted automatically."
        icon="archive"
      >
        <button class="btn btn-secondary" type="button" onclick={selectCore}>Load core scopes</button>
      </EmptyState>
    </div>
  {:else}
    <div class="export-list">
      {#each entries as entry (entry.export_id)}
        {@const open = openId === entry.export_id}
        {@const fresh = newestId === entry.export_id}
        <article class:open class:fresh class="export-card">
          <div class="export-row">
            <span class="export-glyph"><Icon name="archive" size={18} /></span>
            <button class="export-main" type="button" onclick={() => toggleManifest(entry.export_id)}>
              <span class="export-title">
                <strong>{entry.manifest.created_at ? formatDateTime(entry.manifest.created_at) : entry.export_id}</strong>
                {#if fresh}<span class="badge badge-accent">New</span>{/if}
              </span>
              <span class="export-scopes">
                {#each entry.manifest.scopes.slice(0, 4) as scope}
                  <span class="scope-pill">{scopeMeta(scope)?.label ?? scope}</span>
                {/each}
                {#if entry.manifest.scopes.length > 4}
                  <span class="scope-pill">+{entry.manifest.scopes.length - 4}</span>
                {/if}
              </span>
              <span class="export-meta mono">
                {entry.export_id.slice(0, 8)} · {plural(entry.manifest.files.length, 'file')} ·
                {formatBytes(entry.manifest.files.reduce((sum, file) => sum + file.size, 0))}
              </span>
            </button>
            <button
              class="btn btn-sm btn-secondary download-btn"
              type="button"
              onclick={() => download(entry.export_id)}
              disabled={downloading !== null}
            >
              {#if downloading === entry.export_id}
                <Spinner size={13} />
              {:else}
                <Icon name="download" size={14} />
              {/if}
              Download
            </button>
            <button
              class="icon-btn manifest-toggle"
              type="button"
              aria-label={open ? 'Hide manifest' : 'Show manifest'}
              onclick={() => toggleManifest(entry.export_id)}
            >
              <Icon name={open ? 'chevron-down' : 'chevron-right'} size={15} />
            </button>
          </div>

          {#if open}
            <div class="manifest">
              <div class="manifest-head">
                <span class="eyebrow">manifest.json</span>
                <span class="mono">{entry.export_id}</span>
              </div>

              {#if entry.manifest.unsupported_scopes.length > 0}
                <div class="alert alert-warning" style="margin-bottom:.65rem">
                  <Icon name="alert" size={15} />
                  <span>
                    Unsupported: {entry.manifest.unsupported_scopes.join(', ')}.
                    {Object.values(entry.manifest.scope_notes ?? {}).join(' ')}
                  </span>
                </div>
              {/if}

              <div class="manifest-grid">
                <div>
                  <span class="manifest-label">Created</span>
                  <span>{formatDateTime(entry.manifest.created_at)}</span>
                </div>
                <div>
                  <span class="manifest-label">Created by</span>
                  <span>{entry.manifest.created_by}</span>
                </div>
                <div>
                  <span class="manifest-label">Schema</span>
                  <span class="mono">
                    {Object.entries(entry.manifest.schema_versions)
                      .map(([key, value]) => `${key} v${value}`)
                      .join(' · ') || '—'}
                  </span>
                </div>
                <div>
                  <span class="manifest-label">Secrets</span>
                  <span class="good"><Icon name="check" size={12} /> Excluded</span>
                </div>
              </div>

              <div class="file-table">
                <div class="file-head">
                  <span>Member</span>
                  <span>Size</span>
                  <span>SHA-256</span>
                </div>
                {#each entry.manifest.files as file}
                  <div class="file-row">
                    <span class="mono file-path">{file.path}</span>
                    <span class="mono">{formatBytes(file.size)}</span>
                    <span class="mono file-hash" title={file.sha256}>{file.sha256}</span>
                  </div>
                {/each}
              </div>

              <div class="manifest-foot">
                <span class="mono">includes_secrets: false</span>
                <span class="mono">files: {entry.manifest.files.length}</span>
              </div>
            </div>
          {/if}
        </article>
      {/each}
    </div>
  {/if}
</section>

<style>
  .archive-badge {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    padding: 0.35rem 0.65rem;
    border: 1px solid rgb(var(--sage) / 0.2);
    border-radius: 99px;
    color: rgb(var(--sage));
    background: rgb(var(--sage) / 0.06);
    font-size: 0.61rem;
    font-weight: 600;
  }

  .export-layout {
    display: grid;
    grid-template-columns: minmax(0, 1.6fr) minmax(17rem, 0.8fr);
    gap: 1rem;
    align-items: start;
    margin-bottom: 1rem;
  }

  .builder-panel,
  .anatomy-panel,
  .history-panel {
    padding: 1.3rem;
  }

  .panel-head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 1rem;
    margin-bottom: 1rem;
  }

  .panel-head h2 {
    margin-top: 0.14rem;
    font-size: 1.4rem;
  }

  .select-actions {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    color: rgb(var(--muted));
    font-size: 0.6rem;
  }

  .text-btn {
    padding: 0;
    border: 0;
    color: rgb(var(--accent));
    background: transparent;
    font-size: 0.62rem;
    cursor: pointer;
  }

  .text-btn:hover {
    text-decoration: underline;
  }

  .scope-list {
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
  }

  .scope-option {
    display: flex;
    align-items: flex-start;
    gap: 0.65rem;
    padding: 0.7rem;
    border: 1px solid rgb(var(--line) / 0.65);
    border-radius: 0.65rem;
    background: rgb(var(--paper) / 0.38);
    cursor: pointer;
    transition:
      border-color 140ms ease,
      background 140ms ease;
  }

  .scope-option:hover {
    border-color: rgb(var(--line));
    background: rgb(var(--surface) / 0.6);
  }

  .scope-option.checked {
    border-color: rgb(var(--sage) / 0.24);
    background: rgb(var(--sage) / 0.04);
  }

  .scope-option input {
    position: absolute;
    opacity: 0;
    pointer-events: none;
  }

  .scope-check {
    display: grid;
    place-items: center;
    width: 1.25rem;
    height: 1.25rem;
    flex: 0 0 auto;
    margin-top: 0.1rem;
    border: 1px solid rgb(var(--line));
    border-radius: 0.32rem;
    color: transparent;
    background: rgb(var(--surface));
  }

  .scope-option.checked .scope-check {
    border-color: rgb(var(--sage));
    color: rgb(var(--paper));
    background: rgb(var(--sage));
  }

  .scope-copy {
    display: flex;
    min-width: 0;
    flex: 1;
    flex-direction: column;
    gap: 0.15rem;
  }

  .scope-title {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.45rem;
  }

  .scope-title strong {
    font-size: 0.75rem;
    font-weight: 600;
  }

  .scope-tag {
    padding: 0.1rem 0.35rem;
    border-radius: 99px;
    color: rgb(var(--muted));
    background: rgb(var(--line) / 0.32);
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.46rem;
    letter-spacing: 0.03em;
    text-transform: uppercase;
  }

  .scope-tag.tone-accent {
    color: rgb(var(--accent));
    background: rgb(var(--accent-soft) / 0.7);
  }

  .scope-tag.tone-sage {
    color: rgb(var(--sage));
    background: rgb(var(--sage) / 0.08);
  }

  .scope-tag.tone-amber {
    color: rgb(var(--amber));
    background: rgb(var(--amber) / 0.08);
  }

  .scope-description {
    color: rgb(var(--muted));
    font-size: 0.64rem;
    line-height: 1.45;
  }

  .build-foot {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    margin-top: 1rem;
    padding-top: 0.9rem;
    border-top: 1px solid rgb(var(--line) / 0.6);
  }

  .build-foot p {
    max-width: 29rem;
    margin-top: 0.15rem;
    color: rgb(var(--muted));
    font-size: 0.63rem;
  }

  .format-note {
    display: flex;
    gap: 0.65rem;
    margin-top: 0.9rem;
    padding: 0.7rem;
    border-radius: 0.6rem;
    background: rgb(var(--accent-soft) / 0.35);
  }

  .format-icon {
    color: rgb(var(--accent));
  }

  .format-note p {
    color: rgb(var(--ink) / 0.75);
    font-size: 0.63rem;
    line-height: 1.5;
  }

  .format-note code {
    padding: 0.05rem 0.2rem;
    border-radius: 0.2rem;
    background: rgb(var(--surface) / 0.7);
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.55rem;
  }

  .anatomy-panel h2 {
    margin: 0.15rem 0 1rem;
    font-size: 1.45rem;
  }

  .anatomy-list {
    display: flex;
    flex-direction: column;
    gap: 0.8rem;
  }

  .anatomy-list li {
    display: flex;
    gap: 0.65rem;
  }

  .anatomy-num {
    color: rgb(var(--accent));
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.55rem;
    letter-spacing: 0.05em;
  }

  .anatomy-list strong {
    font-size: 0.72rem;
  }

  .anatomy-list p {
    margin-top: 0.12rem;
    color: rgb(var(--muted));
    font-size: 0.62rem;
    line-height: 1.45;
  }

  .anatomy-list code {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.54rem;
  }

  .command-note {
    display: flex;
    flex-direction: column;
    gap: 0.28rem;
    margin-top: 1rem;
    padding: 0.65rem;
    border: 1px solid rgb(var(--line) / 0.55);
    border-radius: 0.5rem;
    color: rgb(var(--muted));
    background: rgb(var(--paper) / 0.55);
    font-size: 0.54rem;
  }

  .empty-pad {
    padding: 0.5rem;
  }

  .export-list {
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
  }

  .export-card {
    border: 1px solid rgb(var(--line) / 0.7);
    border-radius: 0.7rem;
    background: rgb(var(--paper) / 0.35);
    overflow: hidden;
    transition: border-color 140ms ease;
  }

  .export-card.open,
  .export-card:hover {
    border-color: rgb(var(--line));
  }

  .export-card.fresh {
    border-color: rgb(var(--accent) / 0.3);
    background: rgb(var(--accent-soft) / 0.18);
  }

  .export-row {
    display: flex;
    align-items: center;
    gap: 0.7rem;
    padding: 0.7rem;
  }

  .export-glyph {
    display: grid;
    place-items: center;
    width: 2.3rem;
    height: 2.3rem;
    flex: 0 0 auto;
    border-radius: 0.55rem;
    color: rgb(var(--accent));
    background: rgb(var(--accent-soft) / 0.65);
  }

  .export-main {
    display: flex;
    min-width: 0;
    flex: 1;
    flex-direction: column;
    gap: 0.22rem;
    padding: 0;
    border: 0;
    text-align: left;
    background: none;
  }

  .export-title {
    display: flex;
    align-items: center;
    gap: 0.45rem;
  }

  .export-title strong {
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1rem;
    font-weight: 540;
  }

  .export-scopes {
    display: flex;
    flex-wrap: wrap;
    gap: 0.22rem;
  }

  .scope-pill {
    padding: 0.08rem 0.35rem;
    border-radius: 99px;
    color: rgb(var(--muted));
    background: rgb(var(--line) / 0.32);
    font-size: 0.5rem;
  }

  .export-meta {
    color: rgb(var(--muted));
    font-size: 0.52rem;
  }

  .download-btn {
    flex: 0 0 auto;
  }

  .manifest-toggle {
    flex: 0 0 auto;
  }

  .manifest {
    padding: 0.85rem 1rem 0.8rem;
    border-top: 1px solid rgb(var(--line) / 0.55);
    background: rgb(var(--surface) / 0.45);
  }

  .manifest-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    margin-bottom: 0.7rem;
  }

  .manifest-head .mono {
    color: rgb(var(--muted));
    font-size: 0.5rem;
  }

  .manifest-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 0.6rem;
    margin-bottom: 0.8rem;
  }

  .manifest-grid > div {
    display: flex;
    flex-direction: column;
    gap: 0.12rem;
    font-size: 0.6rem;
  }

  .manifest-label {
    color: rgb(var(--muted));
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.48rem;
    letter-spacing: 0.05em;
    text-transform: uppercase;
  }

  .manifest-grid .mono {
    overflow-wrap: anywhere;
    font-size: 0.55rem;
  }

  .good {
    display: inline-flex;
    align-items: center;
    gap: 0.25rem;
    color: rgb(var(--sage));
  }

  .file-table {
    border: 1px solid rgb(var(--line) / 0.55);
    border-radius: 0.45rem;
    overflow: hidden;
  }

  .file-head,
  .file-row {
    display: grid;
    grid-template-columns: minmax(0, 1.6fr) 5rem minmax(0, 1fr);
    gap: 0.6rem;
    padding: 0.35rem 0.55rem;
  }

  .file-head {
    color: rgb(var(--muted));
    background: rgb(var(--line) / 0.17);
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.46rem;
    letter-spacing: 0.05em;
    text-transform: uppercase;
  }

  .file-row {
    border-top: 1px solid rgb(var(--line) / 0.35);
    font-size: 0.54rem;
  }

  .file-path {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .file-hash {
    overflow: hidden;
    color: rgb(var(--muted));
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .manifest-foot {
    display: flex;
    justify-content: space-between;
    gap: 1rem;
    margin-top: 0.55rem;
    color: rgb(var(--muted));
    font-size: 0.5rem;
  }

  @media (max-width: 980px) {
    .export-layout {
      grid-template-columns: 1fr;
    }

    .manifest-grid {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }
  }

  @media (max-width: 620px) {
    .export-row {
      flex-wrap: wrap;
    }

    .download-btn {
      margin-left: auto;
    }

    .manifest-toggle {
      display: none;
    }

    .file-head,
    .file-row {
      grid-template-columns: minmax(0, 1fr) 4rem;
    }

    .file-head span:last-child,
    .file-row span:last-child {
      display: none;
    }
  }
</style>
