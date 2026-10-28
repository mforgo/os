<script lang="ts">
  import { onMount } from 'svelte';
  import EmptyState from '../lib/components/EmptyState.svelte';
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import Spinner from '../lib/components/Spinner.svelte';
  import { api, errorMessage } from '../lib/api';
  import { formatDateTime, formatRelative, plural } from '../lib/format';
  import { toasts } from '../lib/stores/toasts.svelte';
  import type {
    Health,
    JobDetail,
    JobSummary,
    Readiness,
    RuntimeConfig,
  } from '../lib/types';

  let health = $state<Health | null>(null);
  let readiness = $state<Readiness | null>(null);
  let config = $state<RuntimeConfig | null>(null);
  let jobs = $state<JobSummary[]>([]);
  let loading = $state(true);
  let error = $state('');

  let selectedName = $state<string | null>(null);
  let detail = $state<JobDetail | null>(null);
  let detailLoading = $state(false);
  let detailError = $state('');
  let running = $state<string | null>(null);

  const selectedJob = $derived(jobs.find((job) => job.name === selectedName) ?? null);
  const enabledJobs = $derived(jobs.filter((job) => job.enabled).length);
  const failedJobs = $derived(
    jobs.filter((job) => job.last_run?.status === 'failed' || job.last_run?.status === 'error').length,
  );

  function statusTone(status: string | null | undefined): 'ok' | 'warn' | 'bad' | 'idle' {
    if (!status) return 'idle';
    const normalized = status.toLowerCase();
    if (['ok', 'success', 'succeeded', 'completed', 'ready', 'running'].includes(normalized)) {
      return normalized === 'running' ? 'warn' : 'ok';
    }
    if (['failed', 'error', 'critical', 'not_ready'].includes(normalized)) return 'bad';
    if (['warning', 'degraded', 'pending', 'queued'].includes(normalized)) return 'warn';
    return 'idle';
  }

  function scheduleText(schedule: unknown): string {
    if (schedule === null || schedule === undefined) return 'Manual only';
    if (typeof schedule === 'string') return schedule;
    if (typeof schedule === 'object') {
      const value = schedule as Record<string, unknown>;
      const trigger = value.trigger ?? value.type ?? value.kind;
      const expression = value.cron ?? value.expression ?? value.interval ?? value.seconds;
      if (trigger || expression) {
        return [trigger, expression].filter(Boolean).map(String).join(' · ');
      }
      return JSON.stringify(schedule);
    }
    return String(schedule);
  }

  async function load(): Promise<void> {
    loading = true;
    error = '';
    const results = await Promise.allSettled([
      api.health(),
      api.readiness(),
      api.runtimeConfig(),
      api.listJobs(),
    ]);
    const failures: string[] = [];

    if (results[0].status === 'fulfilled') health = results[0].value;
    else failures.push(errorMessage(results[0].reason));

    if (results[1].status === 'fulfilled') readiness = results[1].value;
    else failures.push(errorMessage(results[1].reason));

    if (results[2].status === 'fulfilled') config = results[2].value;
    else failures.push(errorMessage(results[2].reason));

    if (results[3].status === 'fulfilled') {
      jobs = results[3].value.jobs;
      if (!selectedName && jobs.length > 0) selectedName = jobs[0].name;
    } else {
      failures.push(errorMessage(results[3].reason));
    }

    if (failures.length > 0) error = failures[0];
    loading = false;

    if (selectedName) await loadDetail(selectedName);
  }

  async function loadDetail(name: string): Promise<void> {
    selectedName = name;
    detailLoading = true;
    detailError = '';
    try {
      detail = await api.getJob(name);
    } catch (err) {
      detail = null;
      detailError = errorMessage(err);
    } finally {
      detailLoading = false;
    }
  }

  async function runJob(name: string): Promise<void> {
    if (running) return;
    running = name;
    try {
      const result = await api.runJob(name);
      if (result.ok) toasts.success(result.summary || `${name} finished.`);
      else toasts.error(result.summary || `${name} failed.`);
      await load();
      if (selectedName) await loadDetail(selectedName);
    } catch (err) {
      toasts.error(errorMessage(err));
    } finally {
      running = null;
    }
  }

  onMount(load);
</script>

<PageHeader
  eyebrow="Operations"
  title="Admin."
  lede="Liveness, runtime posture, and the jobs that keep the workspace honest. No secrets are displayed here."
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

{#if loading}
  <div class="skeleton" style="height:9rem;margin-bottom:1rem"></div>
  <div class="grid grid-3" style="margin-bottom:1rem">
    {#each [0, 1, 2] as slot (slot)}
      <div class="skeleton" style="height:7.5rem"></div>
    {/each}
  </div>
  <div class="skeleton" style="height:22rem"></div>
{:else}
  <section class:ready={readiness?.ready} class="health-banner">
    <div class="health-mark">
      <Icon name={readiness?.ready ? 'shield' : 'alert'} size={22} />
    </div>
    <div class="health-copy">
      <span class="eyebrow">System status</span>
      <h2>{readiness?.ready ? 'Ready to serve.' : 'Attention required.'}</h2>
      <p>
        {readiness?.ready
          ? `Database ${readiness.db} · all startup checks are satisfied.`
          : `The API is reachable, but readiness is ${readiness?.db ?? 'unknown'}. Check the data directory and database.`}
      </p>
    </div>
    <div class="health-facts">
      <span class="health-pill" class:good={health?.status === 'ok'}>
        <span></span>
        API {health?.status ?? 'unknown'}
      </span>
      <span class="health-pill" class:good={readiness?.ready}>
        <span></span>
        DB {readiness?.db ?? 'unknown'}
      </span>
      <span class="version mono">v{health?.version ?? config?.version ?? '—'}</span>
    </div>
  </section>

  <div class="admin-grid top">
    <section class="panel">
      <div class="panel-head">
        <div>
          <span class="eyebrow">Runtime</span>
          <h2>Configuration.</h2>
        </div>
        <span class="badge">{config?.debug ? 'Debug' : 'Release'}</span>
      </div>
      <dl class="config-list">
        <div>
          <dt>Version</dt>
          <dd class="mono">{config?.version ?? '—'}</dd>
        </div>
        <div>
          <dt>Bind</dt>
          <dd class="mono">{config ? `${config.bind}:${config.port}` : '—'}</dd>
        </div>
        <div>
          <dt>Debug</dt>
          <dd>{config?.debug ? 'On' : 'Off'}</dd>
        </div>
        <div>
          <dt>Data directory</dt>
          <dd>{readiness?.checks.data_dir === false ? 'Missing' : 'Available'}</dd>
        </div>
      </dl>
    </section>

    <section class="panel">
      <div class="panel-head">
        <div>
          <span class="eyebrow">Feature flags</span>
          <h2>Exposure.</h2>
        </div>
      </div>
      <div class="flag-list">
        <div class="flag-row">
          <span>
            <strong>Tailscale only</strong>
            <small>Network boundary</small>
          </span>
          <span class:on={config?.flags.tailscale_only} class="flag">{config?.flags.tailscale_only ? 'On' : 'Off'}</span>
        </div>
        <div class="flag-row">
          <span>
            <strong>SIS enabled</strong>
            <small>Grade import surface</small>
          </span>
          <span class:on={config?.flags.sis_enabled} class="flag">{config?.flags.sis_enabled ? 'On' : 'Off'}</span>
        </div>
        <div class="flag-row">
          <span>
            <strong>SIS automation</strong>
            <small>Experimental fetch</small>
          </span>
          <span class:on={config?.flags.sis_automation} class="flag">{config?.flags.sis_automation ? 'On' : 'Off'}</span>
        </div>
      </div>
      <div class="config-foot">
        <Icon name="shield" size={14} />
        <span>Secrets and session material are excluded from this view.</span>
      </div>
    </section>

    <section class="panel">
      <div class="panel-head">
        <div>
          <span class="eyebrow">Scheduler</span>
          <h2>Job health.</h2>
        </div>
      </div>
      <div class="job-health">
        <div>
          <strong>{jobs.length}</strong>
          <span>registered</span>
        </div>
        <div>
          <strong>{enabledJobs}</strong>
          <span>enabled</span>
        </div>
        <div class:bad={failedJobs > 0}>
          <strong>{failedJobs}</strong>
          <span>last run failed</span>
        </div>
      </div>
      <button class="btn btn-secondary" type="button" onclick={load} disabled={loading} style="width:100%;margin-top:.8rem">
        <Icon name="refresh" size={14} />
        Refresh jobs
      </button>
    </section>
  </div>

  <section class="panel jobs-panel">
    <div class="panel-head">
      <div>
        <span class="eyebrow">Background work</span>
        <h2>Jobs.</h2>
      </div>
      <span class="badge">{plural(jobs.length, 'job')}</span>
    </div>

    {#if jobs.length === 0}
      <div class="empty-pad">
        <EmptyState
          title="No jobs registered."
          description="The scheduler has not registered any job definitions yet."
          icon="clock"
        />
      </div>
    {:else}
      <div class="jobs-layout">
        <div class="job-list">
          {#each jobs as job (job.name)}
            {@const tone = statusTone(job.last_run?.status)}
            <button
              class:active={selectedName === job.name}
              class="job-row"
              type="button"
              onclick={() => loadDetail(job.name)}
            >
              <span class="job-state tone-{tone}"></span>
              <span class="job-copy">
                <strong>{job.name}</strong>
                <span>{job.description}</span>
              </span>
              <span class="job-when">
                {job.last_run ? formatRelative(job.last_run.finished_at ?? job.last_run.started_at) : 'Never'}
              </span>
              <Icon name="chevron-right" size={14} />
            </button>
          {/each}
        </div>

        <div class="job-detail">
          {#if detailLoading}
            <div class="stack">
              <div class="skeleton" style="height:5rem"></div>
              <div class="skeleton" style="height:10rem"></div>
            </div>
          {:else if detailError}
            <div class="alert alert-error">
              <Icon name="alert" size={16} />
              <span>{detailError}</span>
            </div>
          {:else if selectedJob}
            <div class="detail-head">
              <div>
                <span class="eyebrow">Selected job</span>
                <h3>{selectedJob.name}</h3>
                <p>{selectedJob.description}</p>
              </div>
              <button
                class="btn btn-primary"
                type="button"
                onclick={() => runJob(selectedJob.name)}
                disabled={running !== null}
              >
                {#if running === selectedJob.name}
                  <Spinner size={14} />
                {:else}
                  <Icon name="play" size={14} />
                {/if}
                Run now
              </button>
            </div>

            <div class="job-meta">
              <div>
                <span class="manifest-label">Enabled</span>
                <span>{selectedJob.enabled ? 'Yes' : 'No'}</span>
              </div>
              <div>
                <span class="manifest-label">Schedule</span>
                <span>{scheduleText(selectedJob.schedule)}</span>
              </div>
              <div>
                <span class="manifest-label">Idempotency</span>
                <span class="mono">{selectedJob.idempotency_scope}</span>
              </div>
              <div>
                <span class="manifest-label">Last status</span>
                <span class="status-text tone-{statusTone(selectedJob.last_run?.status)}">
                  {selectedJob.last_run?.status ?? 'never run'}
                </span>
              </div>
            </div>

            {#if detail && detail.runs.length > 0}
              <div class="run-list">
                <span class="section-label">Recent runs</span>
                {#each detail.runs.slice(0, 6) as run}
                  <div class="run-row">
                    <span class="job-state tone-{statusTone(run.status)}"></span>
                    <span class="mono">#{run.id}</span>
                    <span class:bad={statusTone(run.status) === 'bad'} class="run-status">{run.status}</span>
                    <span class="run-time">
                      {run.started_at ? formatDateTime(run.started_at) : '—'}
                      {#if run.finished_at}→ {formatRelative(run.finished_at)}{/if}
                    </span>
                    {#if run.error}<span class="run-error" title={run.error}>{run.error}</span>{/if}
                  </div>
                {/each}
              </div>
            {:else}
              <div class="run-empty">
                <Icon name="history" size={17} />
                <span>No recorded runs yet. Click “Run now” to exercise the job.</span>
              </div>
            {/if}

            {#if detail && detail.logs.length > 0}
              <details class="log-details">
                <summary>Recent logs ({detail.logs.length})</summary>
                <div class="log-list">
                  {#each detail.logs.slice(-40) as log}
                    <div class="log-row">
                      <span class="mono log-time">{formatDateTime(log.ts)}</span>
                      <span class:bad={log.level === 'ERROR'} class="log-level">{log.level}</span>
                      <span>{log.message}</span>
                    </div>
                  {/each}
                </div>
              </details>
            {/if}
          {:else}
            <div class="empty-pad">
              <EmptyState
                title="Select a job."
                description="Its configuration, recent runs, and logs will appear here."
                icon="settings"
              />
            </div>
          {/if}
        </div>
      </div>
    {/if}
  </section>
{/if}

<style>
  .health-banner {
    display: flex;
    align-items: center;
    gap: 1rem;
    margin-bottom: 1rem;
    padding: 1.1rem 1.3rem;
    border: 1px solid rgb(var(--amber) / 0.18);
    border-radius: 0.9rem;
    background:
      linear-gradient(110deg, rgb(var(--amber) / 0.055), transparent 58%),
      rgb(var(--surface) / 0.8);
  }

  .health-banner.ready {
    border-color: rgb(var(--sage) / 0.2);
    background:
      linear-gradient(110deg, rgb(var(--sage) / 0.055), transparent 58%),
      rgb(var(--surface) / 0.8);
  }

  .health-mark {
    display: grid;
    place-items: center;
    width: 3rem;
    height: 3rem;
    flex: 0 0 auto;
    border-radius: 50%;
    color: rgb(var(--amber));
    background: rgb(var(--amber) / 0.1);
  }

  .ready .health-mark {
    color: rgb(var(--sage));
    background: rgb(var(--sage) / 0.1);
  }

  .health-copy {
    flex: 1;
  }

  .health-copy h2 {
    margin-top: 0.1rem;
    font-size: 1.55rem;
  }

  .health-copy p {
    margin-top: 0.2rem;
    color: rgb(var(--muted));
    font-size: 0.68rem;
  }

  .health-facts {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: flex-end;
    gap: 0.4rem;
  }

  .health-pill {
    display: inline-flex;
    align-items: center;
    gap: 0.32rem;
    padding: 0.24rem 0.5rem;
    border-radius: 99px;
    color: rgb(var(--muted));
    background: rgb(var(--line) / 0.32);
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.52rem;
    text-transform: uppercase;
  }

  .health-pill span {
    width: 0.34rem;
    height: 0.34rem;
    border-radius: 50%;
    background: rgb(var(--muted));
  }

  .health-pill.good {
    color: rgb(var(--sage));
    background: rgb(var(--sage) / 0.07);
  }

  .health-pill.good span {
    background: rgb(var(--sage));
  }

  .version {
    color: rgb(var(--muted));
    font-size: 0.55rem;
  }

  .admin-grid {
    display: grid;
    gap: 1rem;
    margin-bottom: 1rem;
  }

  .admin-grid.top {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .admin-grid .panel,
  .jobs-panel {
    padding: 1.25rem;
  }

  .panel-head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 1rem;
    margin-bottom: 0.9rem;
  }

  .panel-head h2 {
    margin-top: 0.12rem;
    font-size: 1.3rem;
  }

  .config-list {
    display: flex;
    flex-direction: column;
  }

  .config-list div {
    display: flex;
    justify-content: space-between;
    gap: 1rem;
    padding: 0.45rem 0;
    border-bottom: 1px solid rgb(var(--line) / 0.5);
    font-size: 0.66rem;
  }

  .config-list div:last-child {
    border-bottom: 0;
  }

  .config-list dt {
    color: rgb(var(--muted));
  }

  .config-list dd {
    margin: 0;
    overflow-wrap: anywhere;
    text-align: right;
  }

  .flag-list {
    display: flex;
    flex-direction: column;
    gap: 0.55rem;
  }

  .flag-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
  }

  .flag-row > span:first-child {
    display: flex;
    flex-direction: column;
  }

  .flag-row strong {
    font-size: 0.68rem;
    font-weight: 550;
  }

  .flag-row small {
    color: rgb(var(--muted));
    font-size: 0.55rem;
  }

  .flag {
    padding: 0.15rem 0.45rem;
    border-radius: 99px;
    color: rgb(var(--muted));
    background: rgb(var(--line) / 0.32);
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.5rem;
    text-transform: uppercase;
  }

  .flag.on {
    color: rgb(var(--sage));
    background: rgb(var(--sage) / 0.08);
  }

  .config-foot {
    display: flex;
    align-items: center;
    gap: 0.35rem;
    margin-top: 0.7rem;
    padding-top: 0.6rem;
    border-top: 1px solid rgb(var(--line) / 0.5);
    color: rgb(var(--muted));
    font-size: 0.54rem;
  }

  .job-health {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 1px;
    overflow: hidden;
    border-radius: 0.5rem;
    background: rgb(var(--line) / 0.5);
  }

  .job-health > div {
    display: flex;
    flex-direction: column;
    padding: 0.6rem;
    background: rgb(var(--paper) / 0.6);
  }

  .job-health strong {
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1.4rem;
    font-weight: 540;
    line-height: 1;
  }

  .job-health span {
    margin-top: 0.2rem;
    color: rgb(var(--muted));
    font-size: 0.5rem;
  }

  .job-health .bad strong {
    color: rgb(var(--rose));
  }

  .jobs-panel {
    margin-bottom: 1rem;
  }

  .jobs-layout {
    display: grid;
    grid-template-columns: minmax(16rem, 0.9fr) minmax(0, 1.65fr);
    gap: 1rem;
    align-items: start;
  }

  .job-list {
    display: flex;
    flex-direction: column;
    overflow: hidden;
    border: 1px solid rgb(var(--line) / 0.6);
    border-radius: 0.7rem;
  }

  .job-row {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    width: 100%;
    padding: 0.65rem 0.7rem;
    border: 0;
    border-bottom: 1px solid rgb(var(--line) / 0.45);
    text-align: left;
    background: transparent;
    cursor: pointer;
    transition: background 130ms ease;
  }

  .job-row:last-child {
    border-bottom: 0;
  }

  .job-row:hover {
    background: rgb(var(--paper) / 0.55);
  }

  .job-row.active {
    background: rgb(var(--accent-soft) / 0.35);
  }

  .job-state {
    width: 0.38rem;
    height: 0.38rem;
    flex: 0 0 auto;
    border-radius: 50%;
    background: rgb(var(--muted) / 0.4);
  }

  .job-state.tone-ok {
    background: rgb(var(--sage));
  }

  .job-state.tone-warn {
    background: rgb(var(--amber));
  }

  .job-state.tone-bad {
    background: rgb(var(--rose));
  }

  .job-copy {
    display: flex;
    min-width: 0;
    flex: 1;
    flex-direction: column;
  }

  .job-copy strong {
    overflow: hidden;
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.6rem;
    font-weight: 500;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .job-copy span {
    overflow: hidden;
    color: rgb(var(--muted));
    font-size: 0.55rem;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .job-when {
    color: rgb(var(--muted));
    font-size: 0.5rem;
    white-space: nowrap;
  }

  .job-detail {
    min-height: 26rem;
    padding: 0.9rem;
    border: 1px solid rgb(var(--line) / 0.6);
    border-radius: 0.7rem;
    background: rgb(var(--paper) / 0.32);
  }

  .detail-head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 1rem;
    margin-bottom: 0.8rem;
  }

  .detail-head h3 {
    margin-top: 0.12rem;
    font-family: 'IBM Plex Mono', monospace;
    font-size: 1rem;
    font-weight: 500;
  }

  .detail-head p {
    max-width: 30rem;
    margin-top: 0.2rem;
    color: rgb(var(--muted));
    font-size: 0.65rem;
  }

  .job-meta {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 0.5rem;
    margin-bottom: 0.9rem;
    padding: 0.65rem;
    border-radius: 0.5rem;
    background: rgb(var(--surface) / 0.58);
  }

  .job-meta > div {
    display: flex;
    min-width: 0;
    flex-direction: column;
    gap: 0.15rem;
    font-size: 0.6rem;
  }

  .job-meta > div > span:last-child {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .manifest-label {
    color: rgb(var(--muted));
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.46rem;
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }

  .status-text {
    text-transform: capitalize;
  }

  .status-text.tone-ok {
    color: rgb(var(--sage));
  }

  .status-text.tone-warn {
    color: rgb(var(--amber));
  }

  .status-text.tone-bad {
    color: rgb(var(--rose));
  }

  .section-label {
    display: block;
    margin-bottom: 0.35rem;
    color: rgb(var(--muted));
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.48rem;
    letter-spacing: 0.05em;
    text-transform: uppercase;
  }

  .run-list {
    margin-bottom: 0.7rem;
  }

  .run-row {
    display: flex;
    align-items: center;
    gap: 0.45rem;
    padding: 0.35rem 0;
    border-bottom: 1px solid rgb(var(--line) / 0.35);
    font-size: 0.56rem;
  }

  .run-row > .mono {
    color: rgb(var(--muted));
  }

  .run-status {
    min-width: 3rem;
    text-transform: capitalize;
  }

  .run-status.bad {
    color: rgb(var(--rose));
  }

  .run-time {
    margin-left: auto;
    color: rgb(var(--muted));
  }

  .run-error {
    max-width: 14rem;
    overflow: hidden;
    color: rgb(var(--rose));
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .run-empty {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    padding: 0.8rem;
    border: 1px dashed rgb(var(--line) / 0.7);
    border-radius: 0.5rem;
    color: rgb(var(--muted));
    font-size: 0.62rem;
  }

  .log-details {
    margin-top: 0.7rem;
    border-top: 1px solid rgb(var(--line) / 0.5);
    padding-top: 0.6rem;
  }

  .log-details summary {
    color: rgb(var(--muted));
    cursor: pointer;
    font-size: 0.6rem;
  }

  .log-list {
    max-height: 13rem;
    margin-top: 0.4rem;
    overflow: auto;
    border: 1px solid rgb(var(--line) / 0.5);
    border-radius: 0.4rem;
    background: rgb(var(--ink) / 0.92);
  }

  .log-row {
    display: grid;
    grid-template-columns: 7.5rem 3.2rem minmax(0, 1fr);
    gap: 0.4rem;
    padding: 0.25rem 0.4rem;
    border-bottom: 1px solid rgb(255 255 255 / 0.06);
    color: rgb(235 230 220 / 0.78);
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.5rem;
  }

  .log-time {
    opacity: 0.55;
  }

  .log-level {
    color: rgb(154 180 159);
  }

  .log-level.bad {
    color: rgb(238 140 130);
  }

  .empty-pad {
    padding: 1rem;
  }

  @media (max-width: 1050px) {
    .admin-grid.top {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }

    .admin-grid.top .panel:last-child {
      grid-column: span 2;
    }
  }

  @media (max-width: 850px) {
    .jobs-layout {
      grid-template-columns: 1fr;
    }

    .job-meta {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }
  }

  @media (max-width: 620px) {
    .health-banner {
      flex-wrap: wrap;
    }

    .health-facts {
      width: 100%;
      justify-content: flex-start;
    }

    .admin-grid.top {
      grid-template-columns: 1fr;
    }

    .admin-grid.top .panel:last-child {
      grid-column: auto;
    }

    .detail-head {
      flex-direction: column;
    }

    .log-row {
      grid-template-columns: 5.5rem 2.7rem minmax(0, 1fr);
    }
  }
</style>
