<script lang="ts">
  import { onMount } from 'svelte';
  import EmptyState from '../lib/components/EmptyState.svelte';
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import { api, errorMessage } from '../lib/api';
  import { formatPercent } from '../lib/format';
  import { formatMoney } from '../lib/money';
  import type {
    Goal,
    HabitAdherence,
    HabitAdherenceReport,
    Project,
    StudyItem,
    WeeklyReview,
  } from '../lib/types';
  import {
    alertName,
    asArray,
    asNumber,
    asRecord,
    completedAtLabel,
    countOf,
    habitSummary,
    kindLabel,
    lifeAlertCount,
    metricLabel,
    sectionData,
    sectionError,
    unavailableNote,
    weekLabel,
  } from '../lib/weekly';

  type DoneItem = { id: number; title: string; kind: string; completed_at: string };
  type StaleItem = { id: number; title: string };
  type NamedRow = { id?: number; name?: string; title?: string };
  type JournalBlock = {
    days_written: number;
    wins?: unknown[];
    gratitude?: unknown[];
    highlight?: unknown[];
  };
  type ReadingFinishedItem = { id: number; title: string; rating: number | null };
  type ReadingProgressItem = { id: number; title: string; progress_pct: number | null };
  type ReadingBlock = {
    planned: number;
    finished: ReadingFinishedItem[];
    in_progress: ReadingProgressItem[];
  };
  type AlertsBlock = { birthdays: NamedRow[]; documents: NamedRow[]; maintenance: NamedRow[] };
  type SpendBlock = {
    month: string;
    income_minor: number;
    expense_minor: number;
    by_category: unknown;
    budgets: unknown;
  };
  type NetWorthBlock = {
    from: string;
    to: string;
    currency: string;
    from_minor: number;
    to_minor: number;
    delta_minor: number;
    accounts: unknown[];
  };
  type WorkoutsBlock = {
    count: number;
    duration_min: number;
    distance_m: number;
    training_load: number;
    by_kind: unknown[];
  };

  const METRICS = [
    { key: 'sleep_hours', label: 'Spánek · Sleep' },
    { key: 'mood', label: 'Nálada · Mood' },
    { key: 'energy', label: 'Energie · Energy' },
    { key: 'weight_kg', label: 'Váha · Weight' },
  ];

  let loading = $state(true);
  let error = $state('');
  let data = $state<WeeklyReview | null>(null);
  let week = $state('');

  const habitBlock = $derived(sectionData<HabitAdherenceReport>(data?.habit_adherence));
  const adherence = $derived(habitSummary(habitBlock));
  const habitRows = $derived(asArray<HabitAdherence>(asRecord(habitBlock)?.habits));
  const goalRows = $derived(asArray<Goal>(sectionData(data?.goals)));
  const projectRows = $derived(asArray<Project>(sectionData(data?.projects)));
  const doneItems = $derived(asArray<DoneItem>(sectionData(data?.what_got_done)));
  const staleRows = $derived(asArray<StaleItem>(sectionData(data?.stale_projects)));
  const studyItems = $derived(
    asArray<StudyItem>(asRecord(sectionData(data?.study))?.items),
  );
  const journal = $derived(sectionData<JournalBlock>(data?.journal_days));
  const reading = $derived(sectionData<ReadingBlock>(data?.reading));
  const readingFinished = $derived(asArray<ReadingFinishedItem>(reading?.finished));
  const readingProgress = $derived(asArray<ReadingProgressItem>(reading?.in_progress));
  const alerts = $derived(sectionData<AlertsBlock>(data?.life_alerts));
  const alertBirthdays = $derived(asArray<NamedRow>(alerts?.birthdays));
  const alertDocuments = $derived(asArray<NamedRow>(alerts?.documents));
  const alertMaintenance = $derived(asArray<NamedRow>(alerts?.maintenance));
  const sleepMood = $derived(asRecord(sectionData(data?.sleep_mood)));
  const visibleMetrics = $derived(METRICS.filter((metric) => sleepMood?.[metric.key] !== undefined));
  const spend = $derived(sectionData<SpendBlock>(data?.spend_vs_budget));
  const netWorth = $derived(sectionData<NetWorthBlock>(data?.net_worth_delta));
  const workouts = $derived(sectionData<WorkoutsBlock>(data?.workouts));
  const satisfaction = $derived(asRecord(data?.satisfaction));
  const satisfactionPrompt = $derived(
    typeof satisfaction?.prompt === 'string' && satisfaction.prompt.trim()
      ? satisfaction.prompt
      : 'How satisfied are you with this week?',
  );

  async function load(): Promise<void> {
    loading = true;
    error = '';
    try {
      data = await api.getWeeklyReview(week || undefined);
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      loading = false;
    }
  }

  onMount(() => {
    void load();
  });
</script>

{#snippet unavailable(value: unknown)}
  <p class="unavailable"><Icon name="alert" size={13} /> {unavailableNote(value)}</p>
{/snippet}

{#snippet alertBucket(title: string, rows: NamedRow[], iconName: 'spark' | 'file' | 'clock')}
  <div class="alert-column">
    <div class="alert-title">
      <span><Icon name={iconName} size={14} /> {title}</span>
      <span class="badge">{rows.length}</span>
    </div>
    {#if rows.length === 0}
      <p class="muted">—</p>
    {:else}
      {#each rows.slice(0, 3) as row, index (row.id ?? `${iconName}-${index}`)}
        <div class="alert-row">{alertName(row)}</div>
      {/each}
    {/if}
  </div>
{/snippet}

<PageHeader
  eyebrow={`Týden · Week · ${weekLabel(data?.week_start, data?.week_end)}`}
  title="Týdenní review."
  lede="A quiet Sunday pass across every domain — what got done, what slipped, what needs attention. Read-only."
>
  <label class="week-picker">
    <span>Týden od · Week of</span>
    <input
      class="input"
      type="date"
      bind:value={week}
      onchange={() => void load()}
      aria-label="Week starting (YYYY-MM-DD)"
    />
  </label>
  <button
    class="btn btn-secondary"
    type="button"
    onclick={() => {
      week = '';
      void load();
    }}
    disabled={loading}
  >
    This week · Týden
  </button>
  <button class="btn btn-secondary" type="button" onclick={() => void load()} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
</PageHeader>

{#if error}
  <div class="alert alert-error" role="alert" style="margin-bottom:1rem">
    <Icon name="alert" size={17} />
    <span>{error}</span>
    <button class="btn btn-sm btn-ghost" style="margin-left:auto" type="button" onclick={() => void load()}>
      Retry
    </button>
  </div>
{/if}

{#if loading}
  <div class="stack">
    <div class="skeleton" style="height:7rem"></div>
    <div class="grid grid-2">
      <div class="skeleton" style="height:16rem"></div>
      <div class="skeleton" style="height:16rem"></div>
    </div>
  </div>
{:else if data}
  <section class="grid grid-4 summary" aria-label="Weekly review at a glance">
    <div class="panel stat">
      <div class="eyebrow">Co uděleno · Done</div>
      <strong>{sectionError(data.what_got_done) ? '—' : doneItems.length}</strong>
      <span class="muted">completed this week</span>
    </div>
    <div class="panel stat">
      <div class="eyebrow">Cíle · Goals</div>
      <strong>{sectionError(data.goals) ? '—' : goalRows.length}</strong>
      <span class="muted">in the plan</span>
    </div>
    <div class="panel stat">
      <div class="eyebrow">Projekty · Projects</div>
      <strong>{sectionError(data.projects) ? '—' : projectRows.length}</strong>
      <span class="muted">in the plan</span>
    </div>
    <div class="panel stat">
      <div class="eyebrow">Zastaralé · Stale</div>
      <strong class:warn={staleRows.length > 0}>
        {sectionError(data.stale_projects) ? '—' : staleRows.length}
      </strong>
      <span class="muted">projects without updates</span>
    </div>
  </section>

  <section class="grid grid-2" aria-label="Progress">
    <div class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Dokončené · Completed</div>
          <h2 style="margin-top:.3rem">Co uděleno · What got done</h2>
        </div>
        <span class="badge badge-sage">{doneItems.length}</span>
      </div>
      <div class="panel-body tight">
        {#if sectionError(data.what_got_done)}
          {@render unavailable(data.what_got_done)}
        {:else if doneItems.length === 0}
          <p class="muted">Nothing completed this week yet.</p>
        {:else}
          {#each doneItems.slice(0, 12) as item (item.id)}
            <div class="task-row">
              <Icon name="check" size={14} />
              <div class="task-copy">
                <strong>{item.title}</strong>
                <span class="muted">{kindLabel(item.kind)} · {completedAtLabel(item.completed_at)}</span>
              </div>
            </div>
          {/each}
          {#if doneItems.length > 12}
            <p class="muted">+{doneItems.length - 12} more</p>
          {/if}
        {/if}
      </div>
    </div>

    <div class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Směr · Direction</div>
          <h2 style="margin-top:.3rem">Cíle · Goals</h2>
        </div>
        <a class="btn btn-sm btn-ghost" href="#/plan">Plán</a>
      </div>
      <div class="panel-body tight">
        {#if sectionError(data.goals)}
          {@render unavailable(data.goals)}
        {:else if goalRows.length === 0}
          <p class="muted">No goals yet.</p>
        {:else}
          {#each goalRows.slice(0, 6) as goal (goal.id)}
            <div class="task-row">
              <div class="task-copy">
                <strong>{goal.title}</strong>
                <span class="muted">{goal.horizon ?? '—'} · {goal.status}</span>
              </div>
              <span class="badge">{goal.status}</span>
            </div>
          {/each}
        {/if}
      </div>
    </div>
  </section>

  <section class="grid grid-2" aria-label="Projects and habits">
    <div class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Projekty · Projects</div>
          <h2 style="margin-top:.3rem">{projectRows.length} active</h2>
        </div>
        <a class="btn btn-sm btn-ghost" href="#/plan">Plán</a>
      </div>
      <div class="panel-body tight">
        {#if sectionError(data.projects)}
          {@render unavailable(data.projects)}
        {:else if projectRows.length === 0}
          <p class="muted">No projects yet.</p>
        {:else}
          {#each projectRows.slice(0, 6) as project (project.id)}
            <div class="task-row">
              <div class="task-copy">
                <strong>{project.title}</strong>
                <span class="muted">{project.status} · {project.target_date ?? 'no date'}</span>
              </div>
            </div>
          {/each}
        {/if}
        {#if sectionError(data.stale_projects)}
          {@render unavailable(data.stale_projects)}
        {:else if staleRows.length > 0}
          <div class="subhead">
            Zastaralé · Stale projects <span class="badge badge-amber">{staleRows.length}</span>
          </div>
          {#each staleRows.slice(0, 5) as project (project.id)}
            <div class="task-row">
              <div class="task-copy"><strong>{project.title}</strong></div>
              <span class="badge badge-amber">stale</span>
            </div>
          {/each}
        {/if}
      </div>
    </div>

    <div class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Návyky</div>
          <h2 style="margin-top:.3rem">Habit adherence</h2>
        </div>
        <a class="btn btn-sm btn-ghost" href="#/plan">All habits</a>
      </div>
      <div class="panel-body tight">
        {#if sectionError(data.habit_adherence)}
          {@render unavailable(data.habit_adherence)}
        {:else}
          <div class="summary-row">
            <span class="badge badge-accent">{adherence.habits} návyků · habits</span>
            <span class="badge badge-sage">{adherence.done}/{adherence.expected} done</span>
            <span class="badge">{formatPercent(adherence.adherence)}</span>
          </div>
          {#if habitRows.length === 0}
            <p class="muted">No habits tracked this week.</p>
          {:else}
            {#each habitRows.slice(0, 8) as habit (habit.id)}
              <div class="task-row">
                <div class="task-copy">
                  <strong>{habit.title}</strong>
                  <span class="muted">{habit.done}/{habit.expected} · streak {habit.streak}d</span>
                </div>
                <span class="badge">{formatPercent(habit.adherence)}</span>
              </div>
            {/each}
          {/if}
        {/if}
      </div>
    </div>
  </section>

  <section class="grid grid-2" aria-label="Study and journal">
    <div class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Studium · Study</div>
          <h2 style="margin-top:.3rem">Study items</h2>
        </div>
        <span class="badge">{studyItems.length}</span>
      </div>
      <div class="panel-body tight">
        {#if sectionError(data.study)}
          {@render unavailable(data.study)}
        {:else if studyItems.length === 0}
          <p class="muted">Nothing open in study.</p>
        {:else}
          {#each studyItems.slice(0, 8) as item (item.id)}
            <div class="task-row">
              <div class="task-copy">
                <strong>{item.title}</strong>
                <span class="muted">{item.course_code ?? 'study'} · {item.due_date ?? 'no date'}</span>
              </div>
              {#if item.completed}<span class="badge badge-sage">done</span>{/if}
            </div>
          {/each}
        {/if}
      </div>
    </div>

    <div class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Deník · Journal</div>
          <h2 style="margin-top:.3rem">Days written</h2>
        </div>
        <span class="badge badge-accent">{asNumber(journal?.days_written) ?? 0}</span>
      </div>
      <div class="panel-body tight">
        {#if sectionError(data.journal_days)}
          {@render unavailable(data.journal_days)}
        {:else}
          <div class="summary-row">
            <span class="badge">{countOf(journal?.wins)} vítězství · wins</span>
            <span class="badge">{countOf(journal?.gratitude)} vděčnost · gratitude</span>
            <span class="badge">{countOf(journal?.highlight)} highlight</span>
          </div>
          <p class="muted">Journal days are counted from the indexed entries in this week.</p>
        {/if}
      </div>
    </div>
  </section>

  <section class="grid grid-2" aria-label="Reading and life alerts">
    <div class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Čtení · Reading</div>
          <h2 style="margin-top:.3rem">Reading progress</h2>
        </div>
        <a class="btn btn-sm btn-ghost" href="#/mind/reading">Čtení</a>
      </div>
      <div class="panel-body tight">
        {#if sectionError(data.reading)}
          {@render unavailable(data.reading)}
        {:else}
          <div class="summary-row">
            <span class="badge">{asNumber(reading?.planned) ?? 0} planned</span>
            <span class="badge badge-sage">{readingFinished.length} finished</span>
            <span class="badge badge-accent">{readingProgress.length} in progress</span>
          </div>
          {#each readingFinished.slice(0, 4) as item (item.id)}
            <div class="task-row">
              <div class="task-copy"><strong>{item.title}</strong></div>
              <span class="badge badge-sage">{item.rating ?? '—'} ★</span>
            </div>
          {/each}
          {#each readingProgress.slice(0, 4) as item (item.id)}
            <div class="task-row">
              <div class="task-copy"><strong>{item.title}</strong></div>
              <span class="badge">{item.progress_pct ?? 0}%</span>
            </div>
          {/each}
          {#if readingFinished.length === 0 && readingProgress.length === 0}
            <p class="muted">No reading movement this week.</p>
          {/if}
        {/if}
      </div>
    </div>

    <div class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Život · Life</div>
          <h2 style="margin-top:.3rem">Life alerts</h2>
        </div>
        <span class="badge" class:badge-amber={lifeAlertCount(alerts) > 0}>
          {sectionError(data.life_alerts) ? '—' : lifeAlertCount(alerts)}
        </span>
      </div>
      <div class="panel-body tight">
        {#if sectionError(data.life_alerts)}
          {@render unavailable(data.life_alerts)}
        {:else}
          <div class="alert-grid">
            {@render alertBucket('Narozeniny · Birthdays', alertBirthdays, 'spark')}
            {@render alertBucket('Doklady · Documents', alertDocuments, 'file')}
            {@render alertBucket('Údržba · Maintenance', alertMaintenance, 'clock')}
          </div>
        {/if}
      </div>
    </div>
  </section>

  <section class="grid grid-4" aria-label="Body and money signals">
    <div class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Tělo · Body</div>
          <h2 style="margin-top:.3rem">Spánek & nálada</h2>
        </div>
      </div>
      <div class="panel-body tight">
        {#if sectionError(data.sleep_mood)}
          {@render unavailable(data.sleep_mood)}
        {:else if visibleMetrics.length === 0}
          <p class="muted">No metrics logged this week.</p>
        {:else}
          {#each visibleMetrics as metric (metric.key)}
            <div class="task-row">
              <div class="task-copy"><strong>{metric.label}</strong></div>
              <span class="mono">{metricLabel(sleepMood?.[metric.key])}</span>
            </div>
          {/each}
        {/if}
      </div>
    </div>

    <div class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Tréninky · Workouts</div>
          <h2 style="margin-top:.3rem">Workouts</h2>
        </div>
        <span class="badge badge-sage">{asNumber(workouts?.count) ?? 0}</span>
      </div>
      <div class="panel-body tight">
        {#if sectionError(data.workouts)}
          {@render unavailable(data.workouts)}
        {:else if !workouts}
          <p class="muted">No workout summary.</p>
        {:else}
          <div class="task-row">
            <div class="task-copy"><strong>Trvání · Duration</strong></div>
            <span class="mono">{asNumber(workouts.duration_min) ?? 0} min</span>
          </div>
          <div class="task-row">
            <div class="task-copy"><strong>Vzdálenost · Distance</strong></div>
            <span class="mono">{asNumber(workouts.distance_m) ?? 0} m</span>
          </div>
          <div class="task-row">
            <div class="task-copy"><strong>Zátěž · Load</strong></div>
            <span class="mono">{asNumber(workouts.training_load) ?? 0}</span>
          </div>
        {/if}
      </div>
    </div>

    <div class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Peníze · Money</div>
          <h2 style="margin-top:.3rem">{spend?.month ?? 'Spend vs budget'}</h2>
        </div>
        <a class="btn btn-sm btn-ghost" href="#/money">Peníze</a>
      </div>
      <div class="panel-body tight">
        {#if sectionError(data.spend_vs_budget)}
          {@render unavailable(data.spend_vs_budget)}
        {:else if !spend}
          <p class="muted">No spend snapshot.</p>
        {:else}
          <div class="task-row">
            <div class="task-copy"><strong>Výdaje · Spent</strong></div>
            <span class="mono">{formatMoney(asNumber(spend.expense_minor))}</span>
          </div>
          <div class="task-row">
            <div class="task-copy"><strong>Příjmy · Income</strong></div>
            <span class="mono">{formatMoney(asNumber(spend.income_minor))}</span>
          </div>
          <div class="task-row">
            <div class="task-copy"><strong>Rozpočty · Budgets</strong></div>
            <span class="badge">{countOf(spend.budgets)}</span>
          </div>
        {/if}
      </div>
    </div>

    <div class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Jmění · Net worth</div>
          <h2 style="margin-top:.3rem">Delta</h2>
        </div>
      </div>
      <div class="panel-body tight">
        {#if sectionError(data.net_worth_delta)}
          {@render unavailable(data.net_worth_delta)}
        {:else if !netWorth}
          <p class="muted">No net worth delta.</p>
        {:else}
          <div class="task-row">
            <div class="task-copy"><strong>Změna · Change</strong></div>
            <span class="mono" class:warn={asNumber(netWorth.delta_minor) !== null && (asNumber(netWorth.delta_minor) ?? 0) < 0}>
              {formatMoney(asNumber(netWorth.delta_minor), netWorth.currency, { signDisplay: 'always' })}
            </span>
          </div>
          <div class="task-row">
            <div class="task-copy"><strong>Od · From</strong></div>
            <span class="mono">{formatMoney(asNumber(netWorth.from_minor), netWorth.currency)}</span>
          </div>
          <div class="task-row">
            <div class="task-copy"><strong>Do · To</strong></div>
            <span class="mono">{formatMoney(asNumber(netWorth.to_minor), netWorth.currency)}</span>
          </div>
        {/if}
      </div>
    </div>
  </section>

  <section class="panel closing" aria-label="Weekly satisfaction">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Závěrem · Closing</div>
        <h2 style="margin-top:.3rem">Spokojenost · Satisfaction</h2>
      </div>
      <span class="badge badge-accent">{typeof satisfaction?.status === 'string' ? satisfaction.status : 'prompt'}</span>
    </div>
    <div class="panel-body">
      <p class="prompt">{satisfactionPrompt}</p>
      <p class="muted">Jak jste spokojeni s tímto týdnem? Jen si to všimněte — review zůstává jen pro čtení.</p>
    </div>
  </section>
{:else}
  <div class="panel">
    <EmptyState
      title="Weekly review unavailable."
      description="The aggregation could not be loaded. Try refreshing."
      icon="alert"
    />
  </div>
{/if}

<style>
  .week-picker {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    font-size: 0.7rem;
    color: rgb(var(--muted));
  }

  .week-picker :global(.input) {
    width: 10.5rem;
    padding: 0.4rem 0.55rem;
    font-size: 0.72rem;
  }

  .summary {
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

  .stat strong.warn,
  .mono.warn {
    color: rgb(var(--rose));
  }

  .stat .muted {
    font-size: 0.7rem;
  }

  .task-row {
    display: flex;
    align-items: center;
    gap: 0.7rem;
    padding: 0.62rem 0.1rem;
    border-bottom: 1px solid rgb(var(--line) / 0.55);
  }

  .task-row:last-child {
    border-bottom: 0;
  }

  .task-copy {
    display: flex;
    flex: 1;
    flex-direction: column;
    min-width: 0;
    line-height: 1.3;
  }

  .task-copy strong {
    overflow: hidden;
    font-size: 0.78rem;
    font-weight: 550;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .task-copy .muted {
    font-size: 0.62rem;
  }

  .summary-row {
    display: flex;
    flex-wrap: wrap;
    gap: 0.4rem;
    margin-bottom: 0.5rem;
  }

  .subhead {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    margin-top: 0.9rem;
    padding-top: 0.6rem;
    border-top: 1px solid rgb(var(--line) / 0.7);
    color: rgb(var(--muted));
    font-size: 0.72rem;
    font-weight: 600;
  }

  .unavailable {
    display: flex;
    align-items: center;
    gap: 0.45rem;
    margin: 0.35rem 0;
    padding: 0.5rem 0.6rem;
    border-radius: 0.5rem;
    color: rgb(var(--muted));
    background: rgb(var(--line) / 0.28);
    font-size: 0.68rem;
  }

  .alert-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 1rem;
  }

  .alert-column {
    min-width: 0;
  }

  .alert-title {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem;
    margin-bottom: 0.4rem;
    color: rgb(var(--muted));
    font-size: 0.7rem;
    font-weight: 600;
  }

  .alert-title span {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
  }

  .alert-column p {
    font-size: 0.68rem;
  }

  .alert-row {
    overflow: hidden;
    padding: 0.35rem 0;
    border-bottom: 1px solid rgb(var(--line) / 0.5);
    font-size: 0.7rem;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .alert-row:last-child {
    border-bottom: 0;
  }

  .closing {
    margin-top: 1rem;
  }

  .prompt {
    margin: 0;
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1.2rem;
    font-style: italic;
  }

  .closing .muted {
    margin-top: 0.4rem;
    font-size: 0.7rem;
  }

  @media (max-width: 1100px) {
    .alert-grid {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
