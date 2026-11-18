<script lang="ts">
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import { api, errorMessage } from '../lib/api';
  import { formatDate, formatDateTime, toDayKey } from '../lib/format';
  import { addDays, elapsedClock, entryMinutes, formatClock, formatMinutes } from '../lib/time';
  import type {
    PlanSuggestion,
    PlanSuggestionResponse,
    SummaryGroup,
    TimeEntry,
    TimeSummary,
  } from '../lib/types';

  const today = toDayKey(new Date());
  let entries = $state<TimeEntry[]>([]);
  let summary = $state<TimeSummary | null>(null);
  let loading = $state(true);
  let error = $state('');
  let busy = $state<string | null>(null);
  let reloadToken = $state(0);
  let tick = $state(Date.now());

  let timerTitle = $state('');
  let manualTitle = $state('');
  let manualNote = $state('');
  let manualMinutes = $state(30);
  let groupBy = $state<SummaryGroup>('day');
  let from = $state(addDays(today, -6));
  let to = $state(today);
  let planDay = $state(today);
  let plan = $state<PlanSuggestionResponse | null>(null);
  let planBusy = $state(false);
  let planError = $state('');

  const active = $derived(entries.find((entry) => !entry.ended_at) ?? null);
  const elapsedMs = $derived(
    active?.started_at ? Math.max(0, tick - Date.parse(active.started_at)) : 0,
  );
  const trackedToday = $derived(
    entries
      .filter((entry) => entry.started_at?.slice(0, 10) === today)
      .reduce((total, entry) => total + entryMinutes(entry), 0),
  );
  const maxRow = $derived(Math.max(1, ...(summary?.rows.map((row) => row.minutes) ?? [])));

  async function loadPart<T>(request: () => Promise<T>, apply: (value: T) => void): Promise<void> {
    try {
      apply(await request());
    } catch (failure) {
      error = errorMessage(failure);
    }
  }

  async function load(): Promise<void> {
    loading = true;
    error = '';
    await Promise.all([
      loadPart(
        () => api.listEntries({ limit: 200 }),
        (value) => (entries = value.entries ?? []),
      ),
      loadPart(
        () => api.getTimeSummary({ from, to, group_by: groupBy }),
        (value) => (summary = value),
      ),
    ]);
    loading = false;
  }

  $effect(() => {
    void reloadToken;
    void from;
    void to;
    void groupBy;
    void load();
  });

  $effect(() => {
    const interval = window.setInterval(() => (tick = Date.now()), 1000);
    return () => window.clearInterval(interval);
  });

  async function loadPlan(): Promise<void> {
    planBusy = true;
    planError = '';
    try {
      plan = await api.suggestPlan(planDay);
    } catch (failure) {
      plan = null;
      planError = errorMessage(failure);
    } finally {
      planBusy = false;
    }
  }

  /** Manual edit: accepting a suggestion writes scheduled_date/time on the task. */
  async function acceptSuggestion(item: PlanSuggestion): Promise<void> {
    busy = `plan-${item.commitment_id}`;
    planError = '';
    try {
      await api.updateCommitment(item.commitment_id, {
        scheduled_date: planDay,
        ...(item.slot ? { scheduled_time: item.slot.start_at.slice(11, 16) } : {}),
      });
      await loadPlan();
    } catch (failure) {
      planError = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function startTimer(): Promise<void> {
    busy = 'start';
    error = '';
    try {
      const entry = await api.startTimer({
        title: timerTitle.trim() || 'Bez názvu · Untitled',
      });
      entries = [entry, ...entries];
      timerTitle = '';
      tick = Date.now();
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function stopTimer(entry: TimeEntry): Promise<void> {
    busy = `stop-${entry.id}`;
    error = '';
    try {
      await api.stopEntry(entry.id);
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function addManual(): Promise<void> {
    const title = manualTitle.trim();
    if (!title) return;
    const ended = new Date();
    const started = new Date(ended.getTime() - Math.max(1, manualMinutes) * 60_000);
    busy = 'manual';
    error = '';
    try {
      await api.createEntry({
        title,
        started_at: started.toISOString(),
        ended_at: ended.toISOString(),
        note: manualNote.trim() || null,
      });
      manualTitle = '';
      manualNote = '';
      manualMinutes = 30;
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function remove(entry: TimeEntry): Promise<void> {
    busy = `delete-${entry.id}`;
    error = '';
    try {
      await api.deleteEntry(entry.id);
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  function rowDuration(entry: TimeEntry): string {
    if (!entry.ended_at) return elapsedClock(Math.max(0, tick - Date.parse(entry.started_at)));
    return formatMinutes(entryMinutes(entry));
  }
</script>

<PageHeader
  eyebrow="Čas · Time"
  title="Čas."
  lede="Derived totals from your calendar plus a manual start/stop timer. One active timer, no second job."
>
  <button class="btn btn-secondary" type="button" onclick={() => (reloadToken += 1)} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <a class="btn btn-primary" href="#/calendar">
    <Icon name="calendar" size={15} />
    Kalendář
  </a>
</PageHeader>

{#if error}
  <div class="alert alert-error" role="alert" style="margin-bottom:1rem">
    <Icon name="alert" size={17} />
    <span>{error}</span>
    <button class="btn btn-sm btn-ghost" style="margin-left:auto" type="button" onclick={() => (reloadToken += 1)}>
      Retry
    </button>
  </div>
{/if}

<section class="grid grid-3 stats" aria-label="Time at a glance">
  <div class="panel stat">
    <div class="eyebrow">Running timer</div>
    <strong class="clock" class:live={active !== null}>{active ? elapsedClock(elapsedMs) : '00:00:00'}</strong>
    <span class="muted">{active ? active.title : 'no active entry'}</span>
  </div>
  <div class="panel stat">
    <div class="eyebrow">Tracked today</div>
    <strong>{formatMinutes(trackedToday)}</strong>
    <span class="muted">manual entries started {today}</span>
  </div>
  <div class="panel stat">
    <div class="eyebrow">Summary · {from} → {to}</div>
    <strong>{formatMinutes(summary?.total_minutes ?? 0)}</strong>
    <span class="muted">grouped by {groupBy}</span>
  </div>
</section>

<div class="time-grid">
  <section class="panel" aria-label="Timer">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Manual timer</div>
        <h2 style="margin-top:.3rem">Start / Stop</h2>
      </div>
      {#if active}
        <span class="badge badge-accent">running</span>
      {:else}
        <span class="badge">idle</span>
      {/if}
    </div>
    <div class="panel-body">
      <div class="inline-form">
        <input
          class="input"
          type="text"
          aria-label="Timer title"
          placeholder="Na čem pracuješ? · What are you doing?"
          bind:value={timerTitle}
          disabled={active !== null}
          onkeydown={(event) => {
            if (event.key === 'Enter' && !active) void startTimer();
          }}
        />
        {#if active}
          <button
            class="btn btn-accent"
            type="button"
            disabled={busy === `stop-${active.id}`}
            onclick={() => stopTimer(active)}
          >
            <Icon name="x" size={15} />
            Stop
          </button>
        {:else}
          <button
            class="btn btn-primary"
            type="button"
            disabled={busy === 'start'}
            onclick={startTimer}
          >
            <Icon name="play" size={15} />
            Start
          </button>
        {/if}
      </div>
      <p class="hint">
        Started entries are stored as <span class="mono">source=manual</span>; stop writes the end timestamp.
      </p>

      <div class="divider"></div>

      <div class="eyebrow">Add past work</div>
      <div class="inline-form manual-form">
        <input
          class="input"
          type="text"
          aria-label="Manual entry title"
          placeholder="Ruční záznam · Manual entry…"
          bind:value={manualTitle}
          onkeydown={(event) => {
            if (event.key === 'Enter') void addManual();
          }}
        />
        <input
          class="input minutes"
          type="number"
          min="1"
          max="1440"
          aria-label="Minutes"
          bind:value={manualMinutes}
        />
        <button
          class="btn btn-secondary btn-sm"
          type="button"
          disabled={busy === 'manual' || !manualTitle.trim()}
          onclick={addManual}
        >
          Add
        </button>
      </div>
      <input
        class="input"
        type="text"
        aria-label="Manual entry note"
        placeholder="Note (optional)"
        bind:value={manualNote}
      />
    </div>
  </section>

  <section class="panel" aria-label="Daily plan">
    <div class="panel-header">
      <div>
        <div class="eyebrow">T7 · Auto suggestion</div>
        <h2 style="margin-top:.3rem">Naplánovat den · Plan my day</h2>
      </div>
      <span class="badge badge-sage">{plan?.suggestions.length ?? 0} suggestions</span>
    </div>
    <div class="panel-body">
      <div class="inline-form">
        <input class="input small" type="date" aria-label="Plan day" bind:value={planDay} />
        <button class="btn btn-secondary btn-sm" type="button" disabled={planBusy} onclick={loadPlan}>
          <Icon name="spark" size={14} />
          {planBusy ? 'Planning…' : 'Suggest · Navrhnout'}
        </button>
      </div>
      {#if planError}
        <p class="alert alert-error" role="alert" style="margin-top:.6rem">{planError}</p>
      {/if}
      {#if plan}
        <p class="hint">
          {plan.slots.length} free slots · {plan.suggestions.length} candidates for {plan.date}
        </p>
        <div class="plan-list">
          {#each plan.suggestions as item (item.commitment_id)}
            <div class="plan-row">
              <div class="task-copy">
                <strong>{item.title}</strong>
                <span class="muted">
                  {item.reason} · {formatMinutes(item.estimate_minutes)} · priority {item.priority_score}
                  {item.slot
                    ? ` · ${formatClock(item.slot.start_at)}–${formatClock(item.slot.end_at)}`
                    : ' · no free slot'}
                </span>
              </div>
              <button
                class="btn btn-primary btn-sm"
                type="button"
                disabled={busy === `plan-${item.commitment_id}` || !item.slot}
                onclick={() => void acceptSuggestion(item)}
              >
                Schedule
              </button>
            </div>
          {:else}
            <p class="muted">Nothing due — enjoy the day.</p>
          {/each}
        </div>
      {/if}
    </div>
  </section>

  <section class="panel" aria-label="Time summary">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Derived + manual</div>
        <h2 style="margin-top:.3rem">Souhrn · Summary</h2>
      </div>
    </div>
    <div class="panel-body">
      <div class="summary-controls">
        <select class="select" aria-label="Group summary by" bind:value={groupBy}>
          <option value="day">den · day</option>
          <option value="project">projekt · project</option>
          <option value="area">oblast · area</option>
        </select>
        <input class="input" type="date" aria-label="Summary from" bind:value={from} />
        <span class="muted">–</span>
        <input class="input" type="date" aria-label="Summary to" bind:value={to} />
      </div>
      {#if summary && summary.rows.length > 0}
        <div class="summary-rows">
          {#each summary.rows as row (row.key)}
            <div class="summary-row">
              <div class="summary-head">
                <strong>{row.key}</strong>
                <span class="mono">{formatMinutes(row.minutes)}</span>
              </div>
              <div class="bar-track">
                <div class="bar-fill" style:width={`${Math.round((row.minutes / maxRow) * 100)}%`}></div>
              </div>
              <div class="muted split">
                {formatMinutes(row.manual_minutes)} manual · {formatMinutes(row.derived_minutes)} derived
              </div>
            </div>
          {/each}
        </div>
      {:else}
        <p class="muted" style="padding:1rem 0">No tracked time in this range.</p>
      {/if}
    </div>
  </section>
</div>

<section class="panel entries" aria-label="Time entries">
  <div class="panel-header">
    <div>
      <div class="eyebrow">Entries</div>
      <h2 style="margin-top:.3rem">Záznamy · Time log</h2>
    </div>
    <span class="badge">{entries.length}</span>
  </div>
  <div class="panel-body">
    {#if entries.length === 0}
      <p class="muted" style="padding:1rem 0">No time entries yet. Start the timer above.</p>
    {:else}
      <div class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th>Title</th>
              <th>Started</th>
              <th>Ended</th>
              <th class="num">Duration</th>
              <th>Source</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {#each entries as entry (entry.id)}
              <tr>
                <td>
                  <strong>{entry.title || '—'}</strong>
                  {#if entry.note}<div class="muted note">{entry.note}</div>{/if}
                </td>
                <td class="mono">{formatDateTime(entry.started_at)}</td>
                <td class="mono">{entry.ended_at ? formatDateTime(entry.ended_at) : 'running'}</td>
                <td class="num mono">{rowDuration(entry)}</td>
                <td>
                  <span class={`badge ${entry.source === 'manual' ? 'badge-sage' : ''}`}>{entry.source}</span>
                </td>
                <td>
                  {#if !entry.ended_at}
                    <button
                      class="btn btn-sm btn-ghost"
                      type="button"
                      disabled={busy === `stop-${entry.id}`}
                      onclick={() => stopTimer(entry)}
                    >
                      Stop
                    </button>
                  {:else}
                    <button
                      class="btn btn-sm btn-ghost"
                      type="button"
                      aria-label={`Delete ${entry.title}`}
                      disabled={busy === `delete-${entry.id}`}
                      onclick={() => remove(entry)}
                    >
                      <Icon name="trash" size={14} />
                    </button>
                  {/if}
                </td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
    {/if}
    <p class="hint">Range: {formatDate(from)} – {formatDate(to)} · duration shown from stored minutes or timestamps.</p>
  </div>
</section>

<style>
  .stats {
    margin-bottom: 1rem;
  }

  .stat {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    padding: 1rem 1.1rem;
  }

  .stat strong {
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 2rem;
    font-weight: 500;
    line-height: 1;
  }

  .stat strong.clock {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 1.75rem;
    font-variant-numeric: tabular-nums;
  }

  .stat strong.clock.live {
    color: rgb(var(--accent));
  }

  .stat .muted {
    font-size: 0.68rem;
  }

  .plan-list {
    margin-top: 0.5rem;
  }

  .plan-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.6rem;
    padding: 0.45rem 0;
    border-bottom: 1px solid rgb(var(--line) / 0.55);
  }

  .plan-row:last-child {
    border-bottom: 0;
  }

  .plan-row .task-copy strong {
    font-size: 0.75rem;
    font-weight: 550;
  }

  .plan-row .task-copy .muted {
    font-size: 0.64rem;
  }

  .time-grid {
    display: grid;
    grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr);
    gap: 1rem;
    align-items: start;
    margin-bottom: 1rem;
  }

  .inline-form {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    margin-bottom: 0.55rem;
  }

  .inline-form .input:first-child {
    flex: 1;
    min-width: 0;
  }

  .manual-form .minutes {
    width: 5rem;
  }

  .hint {
    color: rgb(var(--muted));
    font-size: 0.68rem;
  }

  .divider {
    margin: 1rem 0;
    border-top: 1px solid rgb(var(--line) / 0.6);
  }

  .summary-controls {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.4rem;
    margin-bottom: 0.9rem;
  }

  .summary-controls :global(.select) {
    width: auto;
    min-width: 8rem;
  }

  .summary-controls :global(.input) {
    width: auto;
    min-height: 2.2rem;
    padding: 0.35rem 0.5rem;
    font-size: 0.74rem;
  }

  .summary-rows {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
  }

  .summary-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.6rem;
    font-size: 0.75rem;
  }

  .summary-head .mono {
    color: rgb(var(--muted));
  }

  .bar-track {
    height: 0.4rem;
    margin: 0.3rem 0;
    overflow: hidden;
    border-radius: 99px;
    background: rgb(var(--line) / 0.45);
  }

  .bar-fill {
    height: 100%;
    min-width: 2px;
    border-radius: inherit;
    background: rgb(var(--sage) / 0.7);
  }

  .split {
    font-size: 0.64rem;
  }

  .entries .panel-body {
    padding-top: 0.6rem;
  }

  .note {
    max-width: 22rem;
    overflow: hidden;
    font-size: 0.68rem;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  @media (max-width: 1000px) {
    .time-grid {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
