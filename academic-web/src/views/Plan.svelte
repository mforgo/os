<script lang="ts">
  import type { ComponentProps } from 'svelte';
  import { onMount } from 'svelte';
  import Icon from '../lib/components/Icon.svelte';
  import MonthGrid from '../lib/components/MonthGrid.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import { api, errorMessage } from '../lib/api';
  import { toDayKey } from '../lib/format';
  import { addMonths } from '../lib/time';
  import type {
    Area,
    BoardView,
    Commitment,
    Goal,
    HabitAdherence,
    MonthGridItem,
    Project,
    Quadrant,
  } from '../lib/types';

  type Tab = 'tasks' | 'inbox' | 'habits' | 'goals' | 'projects' | 'board' | 'calendar';
  const tabs: { id: Tab; label: string; icon: ComponentProps<typeof Icon>['name'] }[] = [
    { id: 'tasks', label: 'Úkoly · Tasks', icon: 'check' },
    { id: 'inbox', label: 'Inbox', icon: 'archive' },
    { id: 'habits', label: 'Návyky', icon: 'flame' },
    { id: 'goals', label: 'Cíle', icon: 'award' },
    { id: 'projects', label: 'Projekty', icon: 'layers' },
    { id: 'board', label: 'Board', icon: 'stack' },
    { id: 'calendar', label: 'Kalendar · Calendar', icon: 'calendar' },
  ];
  const quadrantOrder: Quadrant[] = ['do', 'schedule', 'delegate', 'eliminate'];
  const quadrantLabels: Record<Quadrant, string> = {
    do: 'Dělat · Do',
    schedule: 'Naplánovat · Schedule',
    delegate: 'Delegovat · Delegate',
    eliminate: 'Eliminovat · Eliminate',
  };
  // Importance × urgency presets used by one-click inbox triage (O3).
  const triagePresets: Record<Quadrant, { importance: number; urgency: number }> = {
    do: { importance: 4, urgency: 3 },
    schedule: { importance: 4, urgency: 1 },
    delegate: { importance: 1, urgency: 4 },
    eliminate: { importance: 1, urgency: 1 },
  };

  let tab = $state<Tab>('tasks');
  let loading = $state(true);
  let error = $state('');
  let areas = $state<Area[]>([]);
  let commitments = $state<Commitment[]>([]);
  let inbox = $state<Commitment[]>([]);
  let habits = $state<HabitAdherence[]>([]);
  let goals = $state<Goal[]>([]);
  let projects = $state<Project[]>([]);
  let board = $state<BoardView | null>(null);
  let calendarAnchor = $state(toDayKey(new Date()));
  let busy = $state<string | null>(null);

  let captureTitle = $state('');
  let habitTitle = $state('');
  let habitTarget = $state(1);
  let goalTitle = $state('');
  let projectTitle = $state('');

  const areaName = $derived(new Map(areas.map((area) => [area.id, area.name])));
  const grouped = $derived.by(() => {
    const columns = Object.fromEntries(quadrantOrder.map((q) => [q, [] as Commitment[]])) as Record<
      Quadrant,
      Commitment[]
    >;
    for (const item of commitments) columns[item.quadrant]?.push(item);
    return columns;
  });
  // Scheduled slots win over due dates so one commitment never occupies two cells.
  const calendarItems = $derived<MonthGridItem[]>(
    commitments.flatMap((item) => {
      if (item.deleted_at) return [];
      const day = item.scheduled_date || item.due_date;
      if (!day) return [];
      return [{
        id: item.id,
        day,
        label: item.title,
        meta: item.scheduled_date ? (item.scheduled_time ?? 'plan') : 'due',
        accent: item.kind === 'deadline' ? 'rgb(var(--amber))' : 'rgb(var(--sage))',
      }];
    }),
  );

  function calendarHeading(day: string): string {
    const date = new Date(`${day}T12:00:00`);
    return Number.isNaN(date.getTime())
      ? day
      : new Intl.DateTimeFormat(undefined, { month: 'long', year: 'numeric' }).format(date);
  }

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
      loadPart(() => api.listAreas(), (value) => (areas = value.areas)),
      loadPart(() => api.listCommitments({ limit: 200 }), (value) => (commitments = value.commitments)),
      loadPart(() => api.getInbox(100), (value) => (inbox = value.commitments)),
      loadPart(() => api.getHabitAdherence(), (value) => (habits = value.habits)),
      loadPart(() => api.listGoals(), (value) => (goals = value.goals)),
      loadPart(() => api.listProjects(), (value) => (projects = value.projects)),
      loadPart(() => api.getBoard(), (value) => (board = value)),
    ]);
    loading = false;
  }

  async function capture(): Promise<void> {
    const title = captureTitle.trim();
    if (!title) return;
    busy = 'capture';
    try {
      await api.createCommitment({ title });
      captureTitle = '';
      await load();
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function finish(item: Commitment): Promise<void> {
    busy = `finish-${item.id}`;
    try {
      await api.completeCommitment(item.id);
      await load();
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function triage(item: Commitment, quadrant: Quadrant): Promise<void> {
    busy = `triage-${item.id}`;
    try {
      await api.triageInbox(item.id, triagePresets[quadrant]);
      await load();
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function logHabit(habit: HabitAdherence): Promise<void> {
    busy = `habit-${habit.id}`;
    try {
      await api.logCommitment(habit.id, {
        status: 'done',
        quantity: habit.target_per_occurrence,
      });
      await load();
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function addHabit(): Promise<void> {
    const title = habitTitle.trim();
    if (!title) return;
    busy = 'add-habit';
    try {
      await api.createCommitment({
        title,
        kind: 'habit',
        recurrence_rrule: 'FREQ=DAILY',
        habit_target_count: habitTarget,
        habit_unit: '×',
      });
      habitTitle = '';
      habitTarget = 1;
      await load();
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function addGoal(): Promise<void> {
    const title = goalTitle.trim();
    if (!title) return;
    busy = 'add-goal';
    try {
      await api.createGoal({ title });
      goalTitle = '';
      await load();
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function addProject(): Promise<void> {
    const title = projectTitle.trim();
    if (!title) return;
    busy = 'add-project';
    try {
      await api.createProject({ title });
      projectTitle = '';
      await load();
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  onMount(load);
</script>

<PageHeader
  eyebrow="Plán · Plan"
  title="Plán."
  lede="Capture first, give meaning later. Importance × urgency decides the quadrant — you never file it twice."
>
  <button class="btn btn-secondary" type="button" onclick={load} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <a class="btn btn-primary" href="#/today">
    <Icon name="home" size={15} />
    Today
  </a>
</PageHeader>

{#if error}
  <div class="alert alert-error" role="alert" style="margin-bottom:1rem">
    <Icon name="alert" size={17} />
    <span>{error}</span>
  </div>
{/if}

<section class="capture" aria-label="Quick capture">
  <Icon name="plus" size={17} />
  <input
    class="input"
    type="text"
    bind:value={captureTitle}
    placeholder="Rychlý záznam — jen název…"
    aria-label="Quick capture"
    onkeydown={(event) => {
      if (event.key === 'Enter') void capture();
    }}
  />
  <button class="btn btn-primary btn-sm" type="button" onclick={capture} disabled={busy === 'capture' || !captureTitle.trim()}>
    Capture
  </button>
</section>

<nav class="tabs" aria-label="Plan sections">
  {#each tabs as entry (entry.id)}
    <button
      class="tab"
      class:active={tab === entry.id}
      type="button"
      onclick={() => (tab = entry.id)}
    >
      <Icon name={entry.icon} size={14} />
      {entry.label}
    </button>
  {/each}
</nav>

{#if loading}
  <div class="skeleton" style="height:20rem"></div>
{:else if tab === 'tasks'}
  <div class="grid grid-2 quadrants">
    {#each quadrantOrder as quadrant (quadrant)}
      <section class="panel quadrant">
        <div class="panel-header">
          <div>
            <div class="eyebrow">Eisenhower</div>
            <h2 style="margin-top:.3rem">{quadrantLabels[quadrant]}</h2>
          </div>
          <span class="badge badge-sage">{grouped[quadrant].length}</span>
        </div>
        <div class="panel-body tight">
          {#if grouped[quadrant].length === 0}
            <p class="muted" style="padding:0.8rem 0">Empty.</p>
          {:else}
            {#each grouped[quadrant] as item (item.id)}
              <div class="task-row">
                <button
                  class="check-btn"
                  type="button"
                  aria-label={`Complete ${item.title}`}
                  disabled={busy === `finish-${item.id}`}
                  onclick={() => finish(item)}
                >
                  <Icon name="check" size={14} />
                </button>
                <div class="task-copy">
                  <strong>{item.title}</strong>
                  <span class="muted">
                    {areaName.get(item.area_id) ?? 'Inbox'} · {item.kind} · {item.priority_score}
                  </span>
                </div>
                {#if item.overdue}<span class="badge badge-rose">overdue</span>{/if}
              </div>
            {/each}
          {/if}
        </div>
      </section>
    {/each}
  </div>
{:else if tab === 'inbox'}
  <section class="panel">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Capture → meaning</div>
        <h2 style="margin-top:.3rem">Inbox</h2>
      </div>
      <span class="badge badge-amber">{inbox.length}</span>
    </div>
    <div class="panel-body tight">
      {#if inbox.length === 0}
        <p class="muted" style="padding:1rem 0">Inbox zero. Capture something above.</p>
      {:else}
        {#each inbox as item (item.id)}
          <div class="triage-row">
            <div class="task-copy">
              <strong>{item.title}</strong>
              <span class="muted">{item.created_at.slice(0, 10)} · captured</span>
            </div>
            {#each quadrantOrder as quadrant (quadrant)}
              <button
                class="btn btn-sm btn-ghost"
                type="button"
                title={quadrantLabels[quadrant]}
                disabled={busy === `triage-${item.id}`}
                onclick={() => triage(item, quadrant)}
              >
                {quadrantLabels[quadrant].split(' · ')[1]}
              </button>
            {/each}
          </div>
        {/each}
      {/if}
    </div>
  </section>
{:else if tab === 'habits'}
  <section class="panel">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Návyky</div>
        <h2 style="margin-top:.3rem">Habit adherence</h2>
      </div>
    </div>
    <div class="panel-body">
      <div class="inline-form">
        <input class="input" type="text" bind:value={habitTitle} placeholder="New daily habit…" aria-label="New habit title" />
        <input class="input small" type="number" min="1" max="99" bind:value={habitTarget} aria-label="Daily target" />
        <button class="btn btn-primary btn-sm" type="button" onclick={addHabit} disabled={busy === 'add-habit' || !habitTitle.trim()}>
          Add habit
        </button>
      </div>
      {#if habits.length === 0}
        <p class="muted" style="padding:1rem 0">No habits tracked yet.</p>
      {:else}
        <div class="table-wrap">
          <table class="table">
            <thead>
              <tr><th>Habit</th><th>Streak</th><th>Done</th><th>Adherence</th><th></th></tr>
            </thead>
            <tbody>
              {#each habits as habit (habit.id)}
                <tr>
                  <td><strong>{habit.title}</strong></td>
                  <td class="num">{habit.streak}d</td>
                  <td class="num">{habit.done}/{habit.expected}</td>
                  <td class="num">{habit.adherence === null ? '—' : `${Math.round(habit.adherence * 100)}%`}</td>
                  <td>
                    <button
                      class="btn btn-sm btn-secondary"
                      type="button"
                      disabled={busy === `habit-${habit.id}`}
                      onclick={() => logHabit(habit)}
                    >
                      Done today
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
{:else if tab === 'goals'}
  <section class="panel">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Cíle</div>
        <h2 style="margin-top:.3rem">Goals</h2>
      </div>
    </div>
    <div class="panel-body">
      <div class="inline-form">
        <input class="input" type="text" bind:value={goalTitle} placeholder="New goal…" aria-label="New goal title" />
        <button class="btn btn-primary btn-sm" type="button" onclick={addGoal} disabled={busy === 'add-goal' || !goalTitle.trim()}>
          Add goal
        </button>
      </div>
      {#if goals.length === 0}
        <p class="muted" style="padding:1rem 0">No goals yet.</p>
      {:else}
        {#each goals as goal (goal.id)}
          <div class="task-row">
            <Icon name="award" size={15} />
            <div class="task-copy">
              <strong>{goal.title}</strong>
              <span class="muted">{areaName.get(goal.area_id) ?? 'Inbox'} · {goal.status}</span>
            </div>
            {#if goal.target_date}<span class="chip">{goal.target_date}</span>{/if}
          </div>
        {/each}
      {/if}
    </div>
  </section>
{:else if tab === 'projects'}
  <section class="panel">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Projekty</div>
        <h2 style="margin-top:.3rem">Projects</h2>
      </div>
    </div>
    <div class="panel-body">
      <div class="inline-form">
        <input class="input" type="text" bind:value={projectTitle} placeholder="New project…" aria-label="New project title" />
        <button class="btn btn-primary btn-sm" type="button" onclick={addProject} disabled={busy === 'add-project' || !projectTitle.trim()}>
          Add project
        </button>
      </div>
      {#if projects.length === 0}
        <p class="muted" style="padding:1rem 0">No projects yet.</p>
      {:else}
        {#each projects as project (project.id)}
          <div class="task-row">
            <Icon name="layers" size={15} />
            <div class="task-copy">
              <strong>{project.title}</strong>
              <span class="muted">{areaName.get(project.area_id) ?? 'Inbox'} · {project.status}</span>
            </div>
            {#if project.target_date}<span class="chip">{project.target_date}</span>{/if}
          </div>
        {/each}
      {/if}
    </div>
  </section>
{:else if tab === 'board' && board}
  <section class="panel">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Board</div>
        <h2 style="margin-top:.3rem">By status</h2>
      </div>
    </div>
    <div class="panel-body">
      <div class="board-columns">
        {#each board.statuses as status (status)}
          <div class="board-column">
            <div class="board-head">
              <span class="mono">{status}</span>
              <span class="badge">{board.columns[status]?.length ?? 0}</span>
            </div>
            {#each board.columns[status] ?? [] as item (item.id)}
              <div class="board-card">
                <strong>{item.title}</strong>
                <span class="muted">{areaName.get(item.area_id) ?? 'Inbox'} · {item.priority_score}</span>
              </div>
            {/each}
          </div>
        {/each}
      </div>
    </div>
  </section>
{:else if tab === 'calendar'}
  <section class="panel">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Kalendar · Calendar</div>
        <h2 style="margin-top:.3rem">{calendarHeading(calendarAnchor)}</h2>
      </div>
      <div class="month-controls">
        <button
          class="btn btn-secondary btn-sm"
          type="button"
          aria-label="Previous month"
          onclick={() => (calendarAnchor = addMonths(calendarAnchor, -1))}
        >
          <Icon name="arrow-left" size={14} />
        </button>
        <button
          class="btn btn-secondary btn-sm"
          type="button"
          onclick={() => (calendarAnchor = toDayKey(new Date()))}
        >
          Today · Dnes
        </button>
        <button
          class="btn btn-secondary btn-sm"
          type="button"
          aria-label="Next month"
          onclick={() => (calendarAnchor = addMonths(calendarAnchor, 1))}
        >
          <Icon name="arrow-right" size={14} />
        </button>
      </div>
    </div>
    <div class="panel-body">
      <MonthGrid
        anchor={calendarAnchor}
        today={toDayKey(new Date())}
        items={calendarItems}
        label="Commitment month grid"
        onday={(day) => (calendarAnchor = day)}
        onitem={() => (tab = 'tasks')}
      />
      <p class="hint">
        Termíny a naplánované úkoly · Due dates and scheduled tasks ({calendarItems.length} total).
        Kliknutí na položku otevře seznam úkolů · Click an item to open the task list.
      </p>
    </div>
  </section>
{/if}

<style>
  .capture {
    display: flex;
    align-items: center;
    gap: 0.7rem;
    margin-bottom: 1rem;
    padding: 0.7rem 0.9rem;
    border: 1px solid rgb(var(--line));
    border-radius: 0.8rem;
    background: rgb(var(--surface));
  }

  .capture :global(.input) {
    flex: 1;
    border: 0;
    background: transparent;
    box-shadow: none;
  }

  .tabs {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
    margin-bottom: 1rem;
    padding-bottom: 0.5rem;
    border-bottom: 1px solid rgb(var(--line));
  }

  .tab {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    padding: 0.45rem 0.7rem;
    border-radius: 0.5rem;
    color: rgb(var(--muted));
    cursor: pointer;
    font-size: 0.74rem;
  }

  .tab:hover {
    background: rgb(var(--surface));
  }

  .tab.active {
    color: rgb(var(--ink));
    background: rgb(var(--surface));
    box-shadow: var(--shadow-sm);
  }

  .quadrants .quadrant {
    min-height: 12rem;
  }

  .task-row,
  .triage-row {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    padding: 0.6rem 0.1rem;
    border-bottom: 1px solid rgb(var(--line) / 0.55);
  }

  .task-row:last-child,
  .triage-row:last-child {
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

  .task-copy .muted,
  .month-controls {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
  }

  .board-card .muted {
    font-size: 0.62rem;
  }

  .check-btn {
    display: grid;
    flex: 0 0 auto;
    place-items: center;
    width: 1.6rem;
    height: 1.6rem;
    border: 1px solid rgb(var(--line));
    border-radius: 0.45rem;
    color: rgb(var(--muted));
    cursor: pointer;
  }

  .check-btn:hover:not(:disabled) {
    border-color: rgb(var(--sage));
    color: rgb(var(--sage));
  }

  .check-btn:disabled {
    opacity: 0.5;
  }

  .inline-form {
    display: flex;
    gap: 0.5rem;
    margin-bottom: 1rem;
    padding-bottom: 1rem;
    border-bottom: 1px solid rgb(var(--line) / 0.6);
  }

  .inline-form .input.small {
    width: 5rem;
  }

  .board-columns {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(12rem, 1fr));
    gap: 0.7rem;
    align-items: start;
  }

  .board-column {
    padding: 0.6rem;
    border: 1px solid rgb(var(--line) / 0.6);
    border-radius: 0.7rem;
    background: rgb(var(--paper) / 0.5);
  }

  .board-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 0.5rem;
    font-size: 0.7rem;
  }

  .board-card {
    display: flex;
    flex-direction: column;
    gap: 0.2rem;
    margin-bottom: 0.4rem;
    padding: 0.55rem 0.6rem;
    border: 1px solid rgb(var(--line) / 0.6);
    border-radius: 0.5rem;
    background: rgb(var(--surface));
  }

  .board-card strong {
    font-size: 0.74rem;
    font-weight: 550;
  }

  @media (max-width: 940px) {
    .quadrants {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
