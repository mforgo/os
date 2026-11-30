<script lang="ts">
  import { onMount } from 'svelte';
  import EmptyState from '../lib/components/EmptyState.svelte';
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import Spinner from '../lib/components/Spinner.svelte';
  import { api, errorMessage } from '../lib/api';
  import { formatBytes, formatDateTime, formatNumber, plural } from '../lib/format';
  import { toasts } from '../lib/stores/toasts.svelte';
  import type { ApkgImportResult, Attachment, ImportJob } from '../lib/types';

  interface ImportHistory {
    job_id: string;
    at: string;
    filename: string;
    status: string;
    merged: Record<string, number>;
  }

  const HISTORY_KEY = 'academic:import-history';
  const ATTACHMENT_LIMIT = 25 * 1024 * 1024;

  let dragging = $state<'apkg' | 'attachment' | null>(null);
  let apkgFile = $state<File | null>(null);
  let uploading = $state(false);
  let result = $state<ApkgImportResult | null>(null);
  let job = $state<ImportJob | null>(null);
  let importError = $state('');
  let history = $state<ImportHistory[]>([]);
  let historyLoading = $state(false);
  let apkgInput = $state<HTMLInputElement>();
  let attachmentInput = $state<HTMLInputElement>();

  let attachments = $state<Attachment[]>([]);
  let attachmentsLoading = $state(true);
  let attachmentError = $state('');
  let attachmentUploading = $state(false);

  const mergedEntries = $derived(
    Object.entries(result?.merged ?? {}).sort(([a], [b]) => a.localeCompare(b)),
  );
  const mergedTotal = $derived(
    Object.values(result?.merged ?? {}).reduce((sum, value) => sum + Number(value || 0), 0),
  );

  function readHistory(): ImportHistory[] {
    try {
      const raw = localStorage.getItem(HISTORY_KEY);
      if (!raw) return [];
      const parsed = JSON.parse(raw) as ImportHistory[];
      return Array.isArray(parsed) ? parsed.slice(0, 8) : [];
    } catch {
      return [];
    }
  }

  function saveHistory(entry: ImportHistory): void {
    history = [entry, ...history.filter((item) => item.job_id !== entry.job_id)].slice(0, 8);
    try {
      localStorage.setItem(HISTORY_KEY, JSON.stringify(history));
    } catch {
      // Private browsing or storage quota — history is a convenience, not a requirement.
    }
  }

  function chooseApkg(file: File | undefined): void {
    if (!file) return;
    importError = '';
    result = null;
    job = null;
    if (!file.name.toLowerCase().endsWith('.apkg')) {
      importError = 'Choose an Anki package (.apkg).';
      return;
    }
    apkgFile = file;
  }

  function onApkgInput(event: Event): void {
    const input = event.currentTarget as HTMLInputElement;
    chooseApkg(input.files?.[0]);
    input.value = '';
  }

  function handleDrop(event: DragEvent, kind: 'apkg' | 'attachment'): void {
    event.preventDefault();
    dragging = null;
    const file = event.dataTransfer?.files?.[0];
    if (!file) return;
    if (kind === 'apkg') chooseApkg(file);
    else void uploadAttachment(file);
  }

  async function startImport(): Promise<void> {
    if (!apkgFile || uploading) return;
    uploading = true;
    importError = '';
    result = null;
    job = null;
    const filename = apkgFile.name;
    try {
      const queued = await api.importApkg(apkgFile);
      result = { ...queued, merged: {} };
      saveHistory({
        job_id: queued.job_id,
        at: new Date().toISOString(),
        filename,
        status: queued.status,
        merged: {},
      });

      // .apkg imports are genuinely asynchronous now: poll until the durable
      // job run reaches a terminal state instead of assuming the upload did it.
      let final: ImportJob | null = null;
      for (let attempt = 0; attempt < 375; attempt += 1) {
        await new Promise<void>((resolve) => window.setTimeout(resolve, 800));
        final = await api.importJob(queued.job_id);
        job = final;
        if (final.status === 'completed' || final.status === 'failed') break;
      }
      if (!final) throw new Error('Import did not report a final status in time.');

      if (final.status === 'failed') {
        result = { ...queued, status: 'failed', merged: {} };
        saveHistory({ job_id: queued.job_id, at: new Date().toISOString(), filename, status: final.status, merged: {} });
        void loadHistory();
        throw new Error(final.error || 'Import job failed.');
      }

      const merged = final.merged ?? {};
      result = { ...queued, status: final.status, merged };
      saveHistory({ job_id: queued.job_id, at: new Date().toISOString(), filename, status: final.status, merged });
      void loadHistory();
      const total = Object.values(merged).reduce((sum, value) => sum + Number(value || 0), 0);
      toasts.success(
        total > 0
          ? `Import complete — ${plural(total, 'record')} merged.`
          : 'Import complete. Nothing new to merge.',
      );
      apkgFile = null;
    } catch (error) {
      importError = errorMessage(error);
    } finally {
      uploading = false;
    }
  }

  async function loadAttachments(): Promise<void> {
    attachmentsLoading = true;
    attachmentError = '';
    try {
      const list = await api.listAttachments();
      attachments = [...list.attachments].sort((a, b) =>
        (b.modified_at ?? b.created_at ?? '').localeCompare(
          a.modified_at ?? a.created_at ?? '',
        ),
      );
    } catch (error) {
      attachmentError = errorMessage(error);
    } finally {
      attachmentsLoading = false;
    }
  }

  async function uploadAttachment(file: File): Promise<void> {
    if (attachmentUploading) return;
    attachmentError = '';
    if (file.size > ATTACHMENT_LIMIT) {
      attachmentError = `“${file.name}” is ${formatBytes(file.size)}. The limit is 25 MB.`;
      return;
    }
    attachmentUploading = true;
    try {
      const uploaded = await api.uploadAttachment(file);
      attachments = [uploaded, ...attachments.filter((item) => item.name !== uploaded.name)];
      toasts.success(`“${uploaded.name}” attached.`);
    } catch (error) {
      attachmentError = errorMessage(error);
    } finally {
      attachmentUploading = false;
    }
  }

  function onAttachmentInput(event: Event): void {
    const input = event.currentTarget as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    if (file) void uploadAttachment(file);
  }

  async function copyAttachment(name: string): Promise<void> {
    const url = `${window.location.origin}${api.attachmentUrl(name)}`;
    try {
      await navigator.clipboard.writeText(url);
      toasts.success('Attachment URL copied.');
    } catch {
      toasts.error('Could not access the clipboard.');
    }
  }

  function attachmentIcon(type: string): 'file' | 'image' | 'pdf' {
    if (type.startsWith('image/')) return 'image';
    if (type.includes('pdf')) return 'pdf';
    return 'file';
  }

  async function loadHistory(): Promise<void> {
    historyLoading = true;
    try {
      const resp = await api.listImports(20);
      const serverItems = (resp.items ?? []).map((item) => ({
        job_id: item.job_id,
        at: item.updated_at || item.created_at || item.recorded_at || new Date().toISOString(),
        filename: String((item.summary as any)?.filename || item.kind || 'import'),
        status: item.status,
        merged: (item.merged as Record<string, number>) || ((item.summary as any)?.merged as Record<string, number>) || {},
      }));
      const local = readHistory();
      const byId = new Map<string, ImportHistory>();
      for (const it of [...serverItems, ...local]) byId.set(it.job_id, it);
      history = [...byId.values()].sort((a,b)=>String(b.at).localeCompare(String(a.at))).slice(0, 12);
    } catch {
      history = readHistory();
    } finally {
      historyLoading = false;
    }
  }

  onMount(() => {
    history = readHistory();
    void loadAttachments();
    void loadHistory();
  });
</script>

<PageHeader
  eyebrow="Ingest"
  title="Import."
  lede="Bring in an Anki package, or park the reference material — lecture PDFs, diagrams, screenshots — beside your cards."
/>

<div class="import-layout">
  <section class="panel import-panel">
    <div class="panel-head">
      <div>
        <span class="eyebrow">Anki package</span>
        <h2>Merge a deck.</h2>
      </div>
      <span class="badge badge-accent">.apkg</span>
    </div>

    <div
      class:dragging={dragging === 'apkg'}
      class:armed={apkgFile !== null}
      class="dropzone"
      role="button"
      tabindex="0"
      onclick={() => apkgInput?.click()}
      onkeydown={(event) => {
        if (event.key === 'Enter' || event.key === ' ') apkgInput?.click();
      }}
      ondragover={(event) => {
        event.preventDefault();
        dragging = 'apkg';
      }}
      ondragleave={() => (dragging = null)}
      ondrop={(event) => handleDrop(event, 'apkg')}
    >
      <input
        bind:this={apkgInput}
        class="visually-hidden"
        type="file"
        accept=".apkg,application/octet-stream"
        onchange={onApkgInput}
      />
      <div class="drop-glyph">
        {#if apkgFile}
          <Icon name="cards" size={26} />
        {:else}
          <Icon name="upload" size={26} />
        {/if}
      </div>
      {#if apkgFile}
        <strong>{apkgFile.name}</strong>
        <span>{formatBytes(apkgFile.size)} · ready to merge</span>
        <span class="drop-hint">Click to choose a different package</span>
      {:else}
        <strong>Drop an .apkg here</strong>
        <span>or click to choose a file</span>
        <span class="drop-hint">Existing notes are merged. Reviews and card state are preserved.</span>
      {/if}
    </div>

    {#if importError}
      <div class="alert alert-error" role="alert" style="margin-top:.8rem">
        <Icon name="alert" size={16} />
        <span>{importError}</span>
      </div>
    {/if}

    <div class="import-actions">
      <button
        class="btn btn-primary"
        type="button"
        onclick={startImport}
        disabled={!apkgFile || uploading}
      >
        {#if uploading}<Spinner size={14} />{:else}<Icon name="upload" size={15} />{/if}
        {uploading ? 'Reading package…' : 'Import package'}
      </button>
      {#if apkgFile && !uploading}
        <button class="btn btn-ghost" type="button" onclick={() => (apkgFile = null)}>
          Clear
        </button>
      {/if}
    </div>

    {#if uploading}
      <div class="import-progress">
        <div class="progress-track"><span></span></div>
        <p>Uploading and merging notes. Large packages can take a moment.</p>
      </div>
    {/if}

    {#if result}
      <div class="result-box">
        <div class="result-head">
          <span class="result-check"><Icon name="check" size={17} /></span>
          <div>
            <strong>Package merged</strong>
            <span class="mono">{result.job_id}</span>
          </div>
          <span class="badge">{result.status}</span>
        </div>
        {#if mergedEntries.length > 0}
          <div class="merge-grid">
            {#each mergedEntries as [key, value]}
              <div class="merge-stat">
                <strong>{formatNumber(Number(value))}</strong>
                <span>{key.replaceAll('_', ' ')}</span>
              </div>
            {/each}
          </div>
        {:else}
          <p class="muted" style="font-size:.78rem;margin-top:.7rem">
            The package contained no new records.
          </p>
        {/if}
        {#if mergedTotal === 0}
          <p class="hint" style="margin-top:.7rem">This can happen when the same package was imported before.</p>
        {/if}
        {#if job?.summary && Object.keys(job.summary).length > 0}
          <details class="job-details">
            <summary>Import job details</summary>
            <dl>
              {#each Object.entries(job.summary) as [key, value]}
                <dt>{key.replaceAll('_', ' ')}</dt>
                <dd class="mono">{String(value)}</dd>
              {/each}
            </dl>
          </details>
        {/if}
      </div>
    {/if}
  </section>

  <aside class="panel history-panel">
    <div class="panel-head">
      <div>
        <span class="eyebrow">This browser</span>
        <h2>Recent imports.</h2>
      </div>
    </div>
    {#if history.length === 0}
      <div class="history-empty">
        <Icon name="history" size={20} />
        <p>Imports you run here will be remembered for quick reference.</p>
      </div>
    {:else}
      <ul class="history-list">
        {#each history as item (item.job_id)}
          <li>
            <span class="history-status"></span>
            <div>
              <strong>{item.filename}</strong>
              <span>{formatDateTime(item.at)} · {item.status}</span>
            </div>
            <span class="history-count">
              +{formatNumber(Object.values(item.merged).reduce((s, n) => s + Number(n || 0), 0))}
            </span>
          </li>
        {/each}
      </ul>
    {/if}
    <p class="hint history-note">
      Import job records live in API process memory. The merged content is permanent; the job ID
      may not be.
    </p>
  </aside>
</div>

<section class="panel attachments-panel">
  <div class="panel-head">
    <div>
      <span class="eyebrow">Reference material</span>
      <h2>Attachments.</h2>
      <p class="panel-sub">
        PDFs, SVGs, and images stored in your vault. 25 MB per file. Links are same-origin and
        protected by the session.
      </p>
    </div>
    <button
      class="btn btn-secondary"
      type="button"
      onclick={() => attachmentInput?.click()}
      disabled={attachmentUploading}
    >
      {#if attachmentUploading}<Spinner size={14} />{:else}<Icon name="plus" size={15} />{/if}
      Upload file
    </button>
  </div>

  <input
    bind:this={attachmentInput}
    class="visually-hidden"
    type="file"
    accept=".pdf,.svg,.png,.jpg,.jpeg,.gif,.webp,image/*,application/pdf,image/svg+xml"
    onchange={onAttachmentInput}
  />

  <div
    class:dragging={dragging === 'attachment'}
    class="attachment-drop"
    role="button"
    tabindex="0"
    onclick={() => attachmentInput?.click()}
    onkeydown={(event) => {
      if (event.key === 'Enter' || event.key === ' ') attachmentInput?.click();
    }}
    ondragover={(event) => {
      event.preventDefault();
      dragging = 'attachment';
    }}
    ondragleave={() => (dragging = null)}
    ondrop={(event) => handleDrop(event, 'attachment')}
  >
    <Icon name="upload" size={18} />
    <span>Drop reference material here, or browse.</span>
  </div>

  {#if attachmentError}
    <div class="alert alert-error" role="alert" style="margin-top:.8rem">
      <Icon name="alert" size={16} />
      <span>{attachmentError}</span>
      <button class="btn btn-sm btn-ghost" style="margin-left:auto" type="button" onclick={loadAttachments}>
        Retry
      </button>
    </div>
  {/if}

  {#if attachmentsLoading}
    <div class="attachment-grid">
      {#each [0, 1, 2] as slot (slot)}
        <div class="skeleton" style="height:5.4rem"></div>
      {/each}
    </div>
  {:else if attachments.length === 0}
    <div class="attachment-empty">
      <EmptyState
        title="No attachments yet."
        description="Upload the PDF that keeps confusing you, or the diagram you redraw every week."
        icon="image"
      />
    </div>
  {:else}
    <div class="attachment-grid">
      {#each attachments as attachment (attachment.name)}
        <article class="attachment-card">
          <a
            class="attachment-open"
            href={api.attachmentUrl(attachment.name)}
            target="_blank"
            rel="noreferrer"
          >
            <span class="attachment-glyph">
              <Icon name={attachmentIcon(attachment.content_type)} size={20} />
            </span>
            <span class="attachment-copy">
              <strong>{attachment.name}</strong>
              <span>
                {formatBytes(attachment.size)} · {formatDateTime(
                  attachment.modified_at ?? attachment.created_at,
                )}
              </span>
            </span>
          </a>
          <button
            class="icon-btn"
            type="button"
            aria-label={`Copy link to ${attachment.name}`}
            title="Copy link"
            onclick={() => copyAttachment(attachment.name)}
          >
            <Icon name="link" size={14} />
          </button>
        </article>
      {/each}
    </div>
  {/if}
</section>

<style>
  .import-layout {
    display: grid;
    grid-template-columns: minmax(0, 1.75fr) minmax(16rem, 1fr);
    gap: 1rem;
    align-items: start;
  }

  .import-panel,
  .history-panel,
  .attachments-panel {
    padding: 1.35rem;
  }

  .panel-head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 1rem;
    margin-bottom: 1rem;
  }

  .panel-head h2 {
    margin-top: 0.15rem;
    font-size: 1.45rem;
  }

  .panel-sub {
    max-width: 38rem;
    margin-top: 0.25rem;
    color: rgb(var(--muted));
    font-size: 0.74rem;
  }

  .dropzone {
    display: flex;
    min-height: 15rem;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 0.35rem;
    padding: 2rem;
    border: 1.5px dashed rgb(var(--line));
    border-radius: 0.9rem;
    background:
      radial-gradient(circle at 50% 0%, rgb(var(--accent) / 0.045), transparent 55%),
      rgb(var(--paper) / 0.55);
    cursor: pointer;
    text-align: center;
    transition:
      border-color 160ms ease,
      background 160ms ease,
      transform 160ms ease;
  }

  .dropzone:hover,
  .dropzone:focus-visible {
    border-color: rgb(var(--accent) / 0.45);
    background-color: rgb(var(--surface) / 0.6);
  }

  .dropzone.dragging,
  .attachment-drop.dragging {
    border-color: rgb(var(--accent));
    background: rgb(var(--accent-soft) / 0.55);
    transform: scale(1.006);
  }

  .dropzone.armed {
    border-style: solid;
    border-color: rgb(var(--sage) / 0.5);
    background: rgb(var(--sage) / 0.035);
  }

  .drop-glyph {
    display: grid;
    place-items: center;
    width: 3.5rem;
    height: 3.5rem;
    margin-bottom: 0.55rem;
    border-radius: 50%;
    color: rgb(var(--accent));
    background: rgb(var(--accent-soft));
  }

  .dropzone strong {
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1.2rem;
    font-weight: 540;
  }

  .dropzone > span {
    max-width: 26rem;
    color: rgb(var(--muted));
    font-size: 0.76rem;
    overflow-wrap: anywhere;
  }

  .dropzone .drop-hint {
    margin-top: 0.45rem;
    font-size: 0.66rem;
  }

  .import-actions {
    display: flex;
    gap: 0.5rem;
    margin-top: 0.9rem;
  }

  .import-progress {
    margin-top: 0.85rem;
  }

  .import-progress p {
    margin-top: 0.4rem;
    color: rgb(var(--muted));
    font-size: 0.68rem;
  }

  .progress-track {
    height: 3px;
    overflow: hidden;
    border-radius: 99px;
    background: rgb(var(--line) / 0.5);
  }

  .progress-track span {
    display: block;
    width: 38%;
    height: 100%;
    border-radius: inherit;
    background: rgb(var(--accent));
    animation: progress 1.25s ease-in-out infinite;
  }

  @keyframes progress {
    from {
      transform: translateX(-110%);
    }
    to {
      transform: translateX(290%);
    }
  }

  .result-box {
    margin-top: 1rem;
    padding: 1rem;
    border: 1px solid rgb(var(--sage) / 0.2);
    border-radius: 0.75rem;
    background: rgb(var(--sage) / 0.035);
  }

  .result-head {
    display: flex;
    align-items: center;
    gap: 0.65rem;
  }

  .result-check {
    display: grid;
    place-items: center;
    width: 2rem;
    height: 2rem;
    border-radius: 50%;
    color: rgb(var(--sage));
    background: rgb(var(--sage) / 0.12);
  }

  .result-head div {
    display: flex;
    flex: 1;
    flex-direction: column;
  }

  .result-head strong {
    font-size: 0.82rem;
  }

  .result-head .mono {
    color: rgb(var(--muted));
    font-size: 0.54rem;
  }

  .merge-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(6rem, 1fr));
    gap: 0.45rem;
    margin-top: 0.8rem;
  }

  .merge-stat {
    display: flex;
    flex-direction: column;
    padding: 0.5rem 0.6rem;
    border-radius: 0.45rem;
    background: rgb(var(--surface) / 0.7);
  }

  .merge-stat strong {
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1.1rem;
    font-weight: 540;
  }

  .merge-stat span {
    color: rgb(var(--muted));
    font-size: 0.56rem;
    text-transform: capitalize;
  }

  .job-details {
    margin-top: 0.75rem;
    border-top: 1px solid rgb(var(--sage) / 0.14);
    padding-top: 0.7rem;
  }

  .job-details summary {
    color: rgb(var(--muted));
    cursor: pointer;
    font-size: 0.66rem;
  }

  .job-details dl {
    display: grid;
    grid-template-columns: 1fr auto;
    gap: 0.25rem 1rem;
    margin-top: 0.5rem;
    font-size: 0.62rem;
  }

  .job-details dt {
    color: rgb(var(--muted));
    text-transform: capitalize;
  }

  .history-panel {
    min-height: 20rem;
  }

  .history-empty {
    display: flex;
    min-height: 13rem;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 0.6rem;
    color: rgb(var(--muted));
    text-align: center;
  }

  .history-empty p {
    max-width: 14rem;
    font-size: 0.7rem;
  }

  .history-list {
    display: flex;
    flex-direction: column;
  }

  .history-list li {
    display: flex;
    align-items: center;
    gap: 0.55rem;
    padding: 0.65rem 0;
    border-bottom: 1px solid rgb(var(--line) / 0.55);
  }

  .history-list li:last-child {
    border-bottom: 0;
  }

  .history-status {
    width: 0.38rem;
    height: 0.38rem;
    flex: 0 0 auto;
    border-radius: 50%;
    background: rgb(var(--sage));
  }

  .history-list div {
    display: flex;
    min-width: 0;
    flex: 1;
    flex-direction: column;
  }

  .history-list strong {
    overflow: hidden;
    font-size: 0.68rem;
    font-weight: 550;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .history-list div span {
    color: rgb(var(--muted));
    font-size: 0.56rem;
  }

  .history-count {
    color: rgb(var(--sage));
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.62rem;
  }

  .history-note {
    margin-top: 0.9rem;
    padding-top: 0.7rem;
    border-top: 1px solid rgb(var(--line) / 0.5);
  }

  .attachments-panel {
    margin-top: 1rem;
  }

  .attachment-drop {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 0.5rem;
    padding: 0.8rem;
    border: 1px dashed rgb(var(--line));
    border-radius: 0.6rem;
    color: rgb(var(--muted));
    cursor: pointer;
    font-size: 0.7rem;
    transition:
      border-color 150ms ease,
      background 150ms ease;
  }

  .attachment-drop:hover {
    border-color: rgb(var(--accent) / 0.4);
    color: rgb(var(--ink));
  }

  .attachment-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(14rem, 1fr));
    gap: 0.6rem;
    margin-top: 0.8rem;
  }

  .attachment-card {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    padding: 0.6rem;
    border: 1px solid rgb(var(--line) / 0.75);
    border-radius: 0.65rem;
    background: rgb(var(--surface) / 0.65);
  }

  .attachment-open {
    display: flex;
    min-width: 0;
    flex: 1;
    align-items: center;
    gap: 0.6rem;
  }

  .attachment-glyph {
    display: grid;
    place-items: center;
    width: 2.3rem;
    height: 2.3rem;
    flex: 0 0 auto;
    border-radius: 0.55rem;
    color: rgb(var(--accent));
    background: rgb(var(--accent-soft));
  }

  .attachment-copy {
    display: flex;
    min-width: 0;
    flex-direction: column;
  }

  .attachment-copy strong {
    overflow: hidden;
    font-size: 0.7rem;
    font-weight: 550;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .attachment-copy span {
    color: rgb(var(--muted));
    font-size: 0.56rem;
  }

  .attachment-card .icon-btn {
    opacity: 0.35;
  }

  .attachment-card:hover .icon-btn {
    opacity: 1;
  }

  .attachment-empty {
    margin-top: 0.7rem;
    padding: 0.4rem;
  }

  @media (max-width: 900px) {
    .import-layout {
      grid-template-columns: 1fr;
    }

    .history-panel {
      min-height: 0;
    }

    .history-empty {
      min-height: 8rem;
    }
  }
</style>
