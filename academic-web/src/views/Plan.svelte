<script lang="ts">
  import type { ComponentProps } from 'svelte';
  import { onMount } from 'svelte';
  import Icon from '../lib/components/Icon.svelte';
  import Modal from '../lib/components/Modal.svelte';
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
  const quadrantHints: Record<Quadrant, string> = {
    do: 'Important · urgent',
    schedule: 'Important · not urgent',
    delegate: 'Urgent · not important',
    eliminate: 'Neither important nor urgent',
  };
  const kindLabels: Record<Commitment['kind'], string> = {
    task: 'Task',
    habit: 'Habit',
    deadline: 'Deadline',
    chore: 'Chore',
    renewal: 'Renewal',
    errand: 'Errand',
  };
  const statusLabels: Record<Commitment['status'], string> = {
    inbox: 'Inbox',
    todo: 'To do',
    doing: 'In progress',
    waiting: 'Waiting',
    done: 'Done',
    cancelled: 'Cancelled',
  };
  const kindOptions: Commitment['kind'][] = ['task', 'deadline', 'chore', 'errand', 'renewal', 'habit'];
  const statusOptions: Commitment['status'][] = ['todo', 'doing', 'waiting', 'inbox'];
  const openStatuses: Commitment['status'][] = ['todo', 'doing', 'waiting'];
  const goalStatusLabels: Record<Goal['status'], string> = {
    active: 'Active',
    on_hold: 'On hold',
    done: 'Done',
    dropped: 'Dropped',
  };
  const projectStatusLabels: Record<Project['status'], string> = {
    idea: 'Idea',
    active: 'Active',
    paused: 'Paused',
    done: 'Done',
    dropped: 'Dropped',
  };
  const importanceLabels: Record<number, string> = {
    1: 'Nice to have',
    2: 'Normal',
    3: 'Important',
    4: 'Critical',
  };
  const urgencyLabels: Record<number, string> = {
    1: 'Whenever',
    2: 'Soon',
    3: 'Urgent',
    4: 'Now',
  };
  function statusLabel(status: string): string {
    return statusLabels[status as Commitment['status']] ?? status;
  }

  type TaskForm = {
    title: string;
    kind: Commitment['kind'];
    area_id: number;
    status: Commitment['status'];
    importance: number;
    urgency: number;
    due_date: string;
    scheduled_date: string;
    notes: string;
  };

  type GoalForm = {
    title: string;
    area_id: number;
    status: Goal['status'];
    horizon: string;
    target_date: string;
    description: string;
  };

  type ProjectForm = {
    title: string;
    area_id: number;
    goal_id: number | null;
    status: Project['status'];
    start_date: string;
    target_date: string;
    description: string;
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
  let captureNotice = $state('');
  let boardNotice = $state('');
  let quadrantNotice = $state('');
  let draggingId = $state<number | null>(null);
  let dragOverStatus = $state<string | null>(null);
  let dragOverQuadrant = $state<Quadrant | null>(null);
  let showCompleted = $state(false);
  let editorOpen = $state(false);
  let editingId = $state<number | null>(null);
  let editingStatus = $state<Commitment['status'] | null>(null);
  let saving = $state(false);
  let formError = $state('');
  let form = $state<TaskForm>(blankForm());
  let habitTitle = $state('');
  let habitTarget = $state(1);
  let goalTitle = $state('');
  let projectTitle = $state('');

  let editingGoalId = $state<number | null>(null);
  let goalEditorOpen = $state(false);
  let savingGoal = $state(false);
  let goalFormError = $state('');
  let goalForm = $state<GoalForm>(blankGoalForm());
  let editingProjectId = $state<number | null>(null);
  let projectEditorOpen = $state(false);
  let savingProject = $state(false);
  let projectFormError = $state('');
  let projectForm = $state<ProjectForm>(blankProjectForm());

  const areaName = $derived(new Map(areas.map((area) => [area.id, area.name])));
  const openCommitments = $derived(
    commitments.filter((item) => openStatuses.includes(item.status)),
  );
  const completedCommitments = $derived(
    commitments.filter((item) => item.status === 'done' || item.status === 'cancelled'),
  );
  const formQuadrant = $derived(quadrantFor(form.importance, form.urgency));
  const formStatusOptions = $derived<Commitment['status'][]>(
    form.status === 'done' || form.status === 'cancelled'
      ? [...statusOptions, form.status]
      : statusOptions,
  );
  const grouped = $derived.by(() => {
    const columns = Object.fromEntries(quadrantOrder.map((q) => [q, [] as Commitment[]])) as Record<
      Quadrant,
      Commitment[]
    >;
    for (const item of openCommitments) columns[item.quadrant]?.push(item);
    return columns;
  });
  // Scheduled slots win over due dates so one commitment never occupies two cells.
  const calendarItems = $derived<MonthGridItem[]>(
    commitments.flatMap((item) => {
      if (item.deleted_at || item.status === 'done' || item.status === 'cancelled') return [];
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

  function quadrantFor(importance: number, urgency: number): Quadrant {
    const highImportance = importance >= 3;
    const highUrgency = urgency >= 3;
    if (highImportance && highUrgency) return 'do';
    if (highImportance) return 'schedule';
    if (highUrgency) return 'delegate';
    return 'eliminate';
  }

  function blankForm(overrides: Partial<TaskForm> = {}): TaskForm {
    return {
      title: '',
      kind: 'task',
      area_id: areas[0]?.id ?? 1,
      status: 'todo',
      importance: 3,
      urgency: 2,
      due_date: '',
      scheduled_date: '',
      notes: '',
      ...overrides,
    };
  }

  function blankGoalForm(overrides: Partial<GoalForm> = {}): GoalForm {
    return {
      title: '',
      area_id: areas[0]?.id ?? 1,
      status: 'active',
      horizon: '',
      target_date: '',
      description: '',
      ...overrides,
    };
  }

  function blankProjectForm(overrides: Partial<ProjectForm> = {}): ProjectForm {
    return {
      title: '',
      area_id: areas[0]?.id ?? 1,
      goal_id: null,
      status: 'active',
      start_date: '',
      target_date: '',
      description: '',
      ...overrides,
    };
  }

  function openGoalEdit(goal: Goal): void {
    editingGoalId = goal.id;
    goalForm = {
      title: goal.title,
      area_id: goal.area_id,
      status: goal.status,
      horizon: goal.horizon ?? '',
      target_date: goal.target_date ?? '',
      description: goal.description ?? '',
    };
    goalFormError = '';
    goalEditorOpen = true;
  }

  function openProjectEdit(project: Project): void {
    editingProjectId = project.id;
    projectForm = {
      title: project.title,
      area_id: project.area_id,
      goal_id: project.goal_id,
      status: project.status,
      start_date: project.start_date ?? '',
      target_date: project.target_date ?? '',
      description: project.description ?? '',
    };
    projectFormError = '';
    projectEditorOpen = true;
  }

  function openHabitEdit(habit: HabitAdherence): void {
    const commitment = commitments.find((item) => item.id === habit.id);
    if (commitment) {
      openEdit(commitment);
    } else {
      error = `Could not find the details for “${habit.title}”. Refresh and try again.`;
    }
  }

  function rowKey(event: KeyboardEvent, action: () => void): void {
    // Ignore keys that bubbled up from a nested control (Done/Edit/Delete…);
    // otherwise Enter would open the editor instead of activating that button.
    if (event.target !== event.currentTarget) return;
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      action();
    }
  }

  async function saveGoal(): Promise<void> {
    const title = goalForm.title.trim();
    if (!title) {
      goalFormError = 'Add a title first.';
      return;
    }
    if (editingGoalId === null) return;
    savingGoal = true;
    goalFormError = '';
    try {
      await api.updateGoal(editingGoalId, {
        title,
        area_id: goalForm.area_id,
        status: goalForm.status,
        horizon: goalForm.horizon || null,
        target_date: goalForm.target_date || null,
        description: goalForm.description,
      });
      goalEditorOpen = false;
      await load();
    } catch (failure) {
      goalFormError = errorMessage(failure);
    } finally {
      savingGoal = false;
    }
  }

  async function removeGoal(): Promise<void> {
    if (editingGoalId === null) return;
    if (!window.confirm(`Delete “${goalForm.title}”?`)) return;
    savingGoal = true;
    try {
      await api.deleteGoal(editingGoalId);
      goalEditorOpen = false;
      await load();
    } catch (failure) {
      goalFormError = errorMessage(failure);
    } finally {
      savingGoal = false;
    }
  }

  async function saveProject(): Promise<void> {
    const title = projectForm.title.trim();
    if (!title) {
      projectFormError = 'Add a title first.';
      return;
    }
    if (editingProjectId === null) return;
    savingProject = true;
    projectFormError = '';
    try {
      await api.updateProject(editingProjectId, {
        title,
        area_id: projectForm.area_id,
        goal_id: projectForm.goal_id,
        status: projectForm.status,
        start_date: projectForm.start_date || null,
        target_date: projectForm.target_date || null,
        description: projectForm.description,
      });
      projectEditorOpen = false;
      await load();
    } catch (failure) {
      projectFormError = errorMessage(failure);
    } finally {
      savingProject = false;
    }
  }

  async function removeProject(): Promise<void> {
    if (editingProjectId === null) return;
    if (!window.confirm(`Delete “${projectForm.title}”?`)) return;
    savingProject = true;
    try {
      await api.deleteProject(editingProjectId);
      projectEditorOpen = false;
      await load();
    } catch (failure) {
      projectFormError = errorMessage(failure);
    } finally {
      savingProject = false;
    }
  }

  function openCreate(initial: Partial<TaskForm> = {}): void {
    editingId = null;
    editingStatus = null;
    form = blankForm(initial);
    formError = '';
    editorOpen = true;
  }

  function openEdit(item: Commitment): void {
    editingId = item.id;
    editingStatus = item.status;
    form = {
      title: item.title,
      kind: item.kind,
      area_id: item.area_id,
      status: item.status,
      importance: item.importance,
      urgency: item.urgency,
      due_date: item.due_date ?? '',
      scheduled_date: item.scheduled_date ?? '',
      notes: item.notes ?? '',
    };
    formError = '';
    editorOpen = true;
  }

  function setQuadrant(quadrant: Quadrant): void {
    const preset = triagePresets[quadrant];
    form.importance = preset.importance;
    form.urgency = preset.urgency;
  }

  async function saveTask(): Promise<void> {
    const title = form.title.trim();
    if (!title) {
      formError = 'Add a title first.';
      return;
    }
    saving = true;
    formError = '';
    try {
      const payload = {
        title,
        kind: form.kind,
        area_id: form.area_id,
        status: form.status,
        importance: form.importance,
        urgency: form.urgency,
        due_date: form.due_date || null,
        scheduled_date: form.scheduled_date || null,
        notes: form.notes,
        ...(editingId !== null && form.status !== 'done' && form.status !== 'cancelled'
          ? { completed_at: null }
          : {}),
        ...(editingId !== null && form.status === 'done' && editingStatus !== 'done'
          ? { completed_at: new Date().toISOString() }
          : {}),
        ...(editingId === null && form.kind === 'habit'
          ? { recurrence_rrule: 'FREQ=DAILY' }
          : {}),
      };
      if (editingId === null) {
        await api.createCommitment(payload);
      } else {
        await api.updateCommitment(editingId, payload);
      }
      editorOpen = false;
      tab = form.status === 'inbox' ? 'inbox' : 'tasks';
      await load();
    } catch (failure) {
      formError = errorMessage(failure);
    } finally {
      saving = false;
    }
  }

  async function deleteById(id: number, title: string): Promise<void> {
    if (!window.confirm(`Delete “${title}”? This cannot be undone.`)) return;
    busy = `delete-${id}`;
    try {
      await api.deleteCommitment(id);
      if (editingId === id) editorOpen = false;
      await load();
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function removeTask(): Promise<void> {
    if (editingId === null) return;
    await deleteById(editingId, form.title);
  }

  async function reopenTask(item: Commitment): Promise<void> {
    busy = `reopen-${item.id}`;
    try {
      await api.reopenCommitment(item.id);
      await load();
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  function beginDrag(item: Commitment, event: DragEvent): void {
    draggingId = item.id;
    boardNotice = '';
    quadrantNotice = '';
    if (event.dataTransfer) {
      event.dataTransfer.effectAllowed = 'move';
      event.dataTransfer.setData('text/plain', String(item.id));
    }
  }

  function endDrag(): void {
    draggingId = null;
    dragOverStatus = null;
    dragOverQuadrant = null;
  }

  function allowDrop(status: string, event: DragEvent): void {
    event.preventDefault();
    if (event.dataTransfer) event.dataTransfer.dropEffect = 'move';
    dragOverStatus = status;
  }

  function allowQuadrantDrop(quadrant: Quadrant, event: DragEvent): void {
    event.preventDefault();
    if (event.dataTransfer) event.dataTransfer.dropEffect = 'move';
    dragOverQuadrant = quadrant;
  }

  async function moveToQuadrant(item: Commitment, quadrant: Quadrant): Promise<void> {
    const preset = triagePresets[quadrant];
    if (item.importance === preset.importance && item.urgency === preset.urgency) return;
    busy = `move-${item.id}`;
    quadrantNotice = '';
    error = '';
    try {
      await api.updateCommitment(item.id, {
        importance: preset.importance,
        urgency: preset.urgency,
      });
      quadrantNotice = `Moved “${item.title}” to ${quadrantLabels[quadrant]}.`;
      await load();
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function dropOnQuadrant(quadrant: Quadrant, event: DragEvent): Promise<void> {
    event.preventDefault();
    const raw = event.dataTransfer?.getData('text/plain');
    const id = raw ? Number(raw) : draggingId;
    dragOverQuadrant = null;
    draggingId = null;
    const item = commitments.find((entry) => entry.id === id);
    if (!item) return;
    await moveToQuadrant(item, quadrant);
  }

  async function moveToStatus(item: Commitment, status: string): Promise<void> {
    if (item.status === status) return;
    busy = `move-${item.id}`;
    boardNotice = '';
    error = '';
    try {
      if (status === 'done') {
        const result = await api.completeCommitment(item.id);
        if (item.recurrence_rrule) {
          boardNotice = `Logged “${item.title}” for today. Habits repeat, so the card stays in its column.`;
        } else if (result.status !== 'done') {
          boardNotice = `Updated “${item.title}”.`;
        }
      } else if (item.status === 'done') {
        await api.reopenCommitment(item.id);
        if (status !== 'todo') await api.updateCommitment(item.id, { status });
      } else {
        await api.updateCommitment(item.id, { status });
      }
      await load();
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function dropOnStatus(status: string, event: DragEvent): Promise<void> {
    event.preventDefault();
    const raw = event.dataTransfer?.getData('text/plain');
    const id = raw ? Number(raw) : draggingId;
    dragOverStatus = null;
    draggingId = null;
    const item = commitments.find((entry) => entry.id === id);
    if (!item) return;
    await moveToStatus(item, status);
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
      const created = await api.createCommitment({ title });
      captureTitle = '';
      captureNotice = `“${created.title}” saved to Inbox. Choose Do, Schedule, Delegate or Eliminate below to turn it into a task.`;
      tab = 'inbox';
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
    placeholder="Quick capture to Inbox — just a title…"
    aria-label="Quick capture"
    onkeydown={(event) => {
      if (event.key === 'Enter') void capture();
    }}
  />
  <button class="btn btn-primary btn-sm" type="button" onclick={capture} disabled={busy === 'capture' || !captureTitle.trim()}>
    Capture
  </button>
  <button
    class="btn btn-secondary btn-sm"
    type="button"
    onclick={() => {
      const title = captureTitle.trim();
      captureTitle = '';
      openCreate(title ? { title } : {});
    }}
  >
    <Icon name="edit" size={14} />
    Details
  </button>
</section>
<p class="hint capture-hint">
  <strong>Capture</strong> saves to Inbox for triage. <strong>Details</strong> lets you set type,
  dates and priority right away.
</p>
{#if captureNotice}
  <div class="capture-note" role="status">
    <Icon name="archive" size={15} />
    <span>{captureNotice}</span>
    <button class="icon-btn" type="button" aria-label="Dismiss" onclick={() => (captureNotice = '')}>
      <Icon name="x" size={14} />
    </button>
  </div>
{/if}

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
  <p class="hint quadrant-hint">
    Drag a task into another section to change its priority. Each section sets the
    importance × urgency preset.
  </p>
  {#if quadrantNotice}
    <div class="capture-note" role="status">
      <Icon name="check" size={15} />
      <span>{quadrantNotice}</span>
      <button class="icon-btn" type="button" aria-label="Dismiss" onclick={() => (quadrantNotice = '')}>
        <Icon name="x" size={14} />
      </button>
    </div>
  {/if}
  <div class="grid grid-2 quadrants">
    {#each quadrantOrder as quadrant (quadrant)}
      <section
        class="panel quadrant"
        class:drag-over={dragOverQuadrant === quadrant}
        aria-label={`${quadrantLabels[quadrant]} section`}
        ondragover={(event) => allowQuadrantDrop(quadrant, event)}
        ondrop={(event) => void dropOnQuadrant(quadrant, event)}
      >
        <div class="panel-header">
          <div>
            <div class="eyebrow">Eisenhower</div>
            <h2 style="margin-top:.3rem">{quadrantLabels[quadrant]}</h2>
          </div>
          <span class="badge badge-sage">{grouped[quadrant].length}</span>
        </div>
        <div class="panel-body tight">
          {#if grouped[quadrant].length === 0}
            <p class="muted" style="padding:0.8rem 0">
              {draggingId === null ? 'No open tasks here.' : 'Drop here to move it.'}
            </p>
          {:else}
            {#each grouped[quadrant] as item (item.id)}
              <div
                class="task-row clickable"
                class:dragging={draggingId === item.id}
                draggable={busy === null}
                role="button"
                tabindex="0"
                title="Click to edit · drag to another section"
                onclick={() => openEdit(item)}
                onkeydown={(event) => rowKey(event, () => openEdit(item))}
                ondragstart={(event) => beginDrag(item, event)}
                ondragend={endDrag}
              >
                <button
                  class="check-btn"
                  type="button"
                  aria-label={`Complete ${item.title}`}
                  disabled={busy === `finish-${item.id}`}
                  onclick={(event) => {
                    event.stopPropagation();
                    void finish(item);
                  }}
                >
                  <Icon name="check" size={14} />
                </button>
                <div class="task-copy">
                  <strong>{item.title}</strong>
                  <span class="muted">
                    {areaName.get(item.area_id) ?? 'Inbox'} · {statusLabels[item.status]} ·
                    {kindLabels[item.kind]} · P{item.priority_score}
                    {#if item.due_date}· due {item.due_date}{/if}
                  </span>
                </div>
                {#if item.overdue}<span class="badge badge-rose">overdue</span>{/if}
                <button
                  class="icon-btn"
                  type="button"
                  aria-label={`Edit ${item.title}`}
                  title="Edit task"
                  onclick={(event) => {
                    event.stopPropagation();
                    openEdit(item);
                  }}
                >
                  <Icon name="edit" size={14} />
                </button>
              </div>
            {/each}
          {/if}
        </div>
      </section>
    {/each}
  </div>

  <section class="panel completed-panel">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Archive</div>
        <h2 style="margin-top:.3rem">Completed</h2>
      </div>
      <button
        class="btn btn-sm btn-ghost"
        type="button"
        onclick={() => (showCompleted = !showCompleted)}
      >
        {showCompleted ? 'Hide' : 'Show'} ({completedCommitments.length})
      </button>
    </div>
    {#if showCompleted}
      <div class="panel-body tight">
        {#if completedCommitments.length === 0}
          <p class="muted" style="padding:1rem 0">Nothing completed yet.</p>
        {:else}
          {#each completedCommitments as item (item.id)}
            <div
              class="task-row completed-row clickable"
              role="button"
              tabindex="0"
              title="Click to edit"
              onclick={() => openEdit(item)}
              onkeydown={(event) => rowKey(event, () => openEdit(item))}
            >
              <Icon name="check" size={15} />
              <div class="task-copy">
                <strong>{item.title}</strong>
                <span class="muted">
                  {statusLabels[item.status]} · {areaName.get(item.area_id) ?? 'Inbox'}
                  {#if item.completed_at}· {item.completed_at.slice(0, 10)}{/if}
                </span>
              </div>
              <button
                class="btn btn-sm btn-ghost"
                type="button"
                disabled={busy === `reopen-${item.id}`}
                onclick={(event) => {
                  event.stopPropagation();
                  void reopenTask(item);
                }}
              >
                Reopen
              </button>
              <button
                class="icon-btn"
                type="button"
                aria-label={`Delete ${item.title}`}
                title="Delete task"
                disabled={busy === `delete-${item.id}`}
                onclick={(event) => {
                  event.stopPropagation();
                  void deleteById(item.id, item.title);
                }}
              >
                <Icon name="trash" size={14} />
              </button>
            </div>
          {/each}
        {/if}
      </div>
    {/if}
  </section>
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
          <div
            class="triage-row clickable"
            role="button"
            tabindex="0"
            title="Click to edit"
            onclick={() => openEdit(item)}
            onkeydown={(event) => rowKey(event, () => openEdit(item))}
          >
            <div class="task-copy">
              <strong>{item.title}</strong>
              <span class="muted">{item.created_at.slice(0, 10)} · captured</span>
            </div>
            <button
              class="icon-btn"
              type="button"
              aria-label={`Edit ${item.title}`}
              title="Edit details"
              onclick={(event) => {
                event.stopPropagation();
                openEdit(item);
              }}
            >
              <Icon name="edit" size={14} />
            </button>
            {#each quadrantOrder as quadrant (quadrant)}
              <button
                class="btn btn-sm btn-ghost"
                type="button"
                title={quadrantLabels[quadrant]}
                disabled={busy === `triage-${item.id}`}
                onclick={(event) => {
                  event.stopPropagation();
                  void triage(item, quadrant);
                }}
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
      <p class="hint">Click a habit to edit it.</p>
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
                <tr
                  class="clickable"
                  role="button"
                  tabindex="0"
                  title="Click to edit"
                  onclick={() => openHabitEdit(habit)}
                  onkeydown={(event) => rowKey(event, () => openHabitEdit(habit))}
                >
                  <td><strong>{habit.title}</strong></td>
                  <td class="num">{habit.streak}d</td>
                  <td class="num">{habit.done}/{habit.expected}</td>
                  <td class="num">{habit.adherence === null ? '—' : `${Math.round(habit.adherence * 100)}%`}</td>
                  <td>
                    <button
                      class="btn btn-sm btn-secondary"
                      type="button"
                      disabled={busy === `habit-${habit.id}`}
                      onclick={(event) => {
                        event.stopPropagation();
                        void logHabit(habit);
                      }}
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
      <p class="hint">Click a goal to edit it.</p>
      {#if goals.length === 0}
        <p class="muted" style="padding:1rem 0">No goals yet.</p>
      {:else}
        {#each goals as goal (goal.id)}
          <div
            class="task-row clickable"
            role="button"
            tabindex="0"
            title="Click to edit"
            onclick={() => openGoalEdit(goal)}
            onkeydown={(event) => rowKey(event, () => openGoalEdit(goal))}
          >
            <Icon name="award" size={15} />
            <div class="task-copy">
              <strong>{goal.title}</strong>
              <span class="muted">{areaName.get(goal.area_id) ?? 'Inbox'} · {goalStatusLabels[goal.status] ?? goal.status}</span>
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
      <p class="hint">Click a project to edit it.</p>
      {#if projects.length === 0}
        <p class="muted" style="padding:1rem 0">No projects yet.</p>
      {:else}
        {#each projects as project (project.id)}
          <div
            class="task-row clickable"
            role="button"
            tabindex="0"
            title="Click to edit"
            onclick={() => openProjectEdit(project)}
            onkeydown={(event) => rowKey(event, () => openProjectEdit(project))}
          >
            <Icon name="layers" size={15} />
            <div class="task-copy">
              <strong>{project.title}</strong>
              <span class="muted">{areaName.get(project.area_id) ?? 'Inbox'} · {projectStatusLabels[project.status] ?? project.status}</span>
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
      <p class="hint board-hint">
        Drag a card between columns to change its status. Dropping on Done completes it; dragging
        out of Done reopens it.
      </p>
      {#if boardNotice}
        <div class="capture-note" role="status">
          <Icon name="check" size={15} />
          <span>{boardNotice}</span>
          <button class="icon-btn" type="button" aria-label="Dismiss" onclick={() => (boardNotice = '')}>
            <Icon name="x" size={14} />
          </button>
        </div>
      {/if}
      <div class="board-columns">
        {#each board.statuses as status (status)}
          <div
            class="board-column"
            class:drag-over={dragOverStatus === status}
            role="region"
            aria-label={`${statusLabel(status)} column`}
            ondragover={(event) => allowDrop(status, event)}
            ondrop={(event) => void dropOnStatus(status, event)}
          >
            <div class="board-head">
              <span class="mono">{statusLabel(status)}</span>
              <span class="badge">{board.columns[status]?.length ?? 0}</span>
            </div>
            {#each board.columns[status] ?? [] as item (item.id)}
              <div
                class="board-card"
                class:dragging={draggingId === item.id}
                draggable={busy === null}
                role="button"
                tabindex="0"
                title="Click to edit · drag to another column"
                onclick={() => openEdit(item)}
                onkeydown={(event) => rowKey(event, () => openEdit(item))}
                ondragstart={(event) => beginDrag(item, event)}
                ondragend={endDrag}
              >
                <strong>{item.title}</strong>
                <span class="muted">
                  {areaName.get(item.area_id) ?? 'Inbox'} · {kindLabels[item.kind]} · P{item.priority_score}
                </span>
              </div>
            {/each}
            {#if (board.columns[status]?.length ?? 0) === 0 && draggingId !== null}
              <p class="board-empty">Drop here</p>
            {/if}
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
        onitem={(item) => {
          const commitment = commitments.find((entry) => entry.id === item.id);
          if (commitment) openEdit(commitment);
          else tab = 'tasks';
        }}
      />
      <p class="hint">
        Termíny a naplánované úkoly · Due dates and scheduled tasks ({calendarItems.length} total).
        Kliknutí na položku otevře úpravy · Click an item to edit it.
      </p>
    </div>
  </section>
{/if}

<Modal
  open={editorOpen}
  title={editingId === null ? 'New task' : 'Edit task'}
  subtitle={editingId === null
    ? 'Set what it is, when it matters, and how urgent it is. It goes straight to your task list.'
    : 'Change anything — type, area, status, priority or dates.'}
  wide
  onclose={() => (editorOpen = false)}
>
  <form
    id="task-form"
    onsubmit={(event) => {
      event.preventDefault();
      void saveTask();
    }}
  >
    <div class="form-grid">
      <label class="field" style="grid-column:1 / -1">
        <span class="label">Title</span>
        <input class="input" bind:value={form.title} placeholder="What needs doing?" />
      </label>
      <label class="field">
        <span class="label">Type</span>
        <select class="select" bind:value={form.kind}>
          {#each kindOptions as kind (kind)}
            <option value={kind}>{kindLabels[kind]}</option>
          {/each}
        </select>
      </label>
      <label class="field">
        <span class="label">Area</span>
        <select class="select" bind:value={form.area_id}>
          {#each areas as area (area.id)}
            <option value={area.id}>{area.name}</option>
          {/each}
        </select>
      </label>
      <label class="field">
        <span class="label">Status</span>
        <select class="select" bind:value={form.status}>
          {#each formStatusOptions as status (status)}
            <option value={status}>{statusLabels[status]}</option>
          {/each}
        </select>
        <span class="hint">Inbox = triage later. To do = ready to work.</span>
      </label>
      <label class="field">
        <span class="label">Due date <span class="hint">(hard deadline)</span></span>
        <input class="input" type="date" bind:value={form.due_date} />
      </label>
      <label class="field">
        <span class="label">Work on <span class="hint">(scheduled date)</span></span>
        <input class="input" type="date" bind:value={form.scheduled_date} />
      </label>
    </div>

    <div class="priority-block">
      <span class="label">Priority</span>
      <p class="hint">Importance × urgency chooses the quadrant. Pick one, or fine-tune below.</p>
      <div class="quadrant-choice">
        {#each quadrantOrder as quadrant (quadrant)}
          <button
            class="quadrant-choice-btn"
            class:active={formQuadrant === quadrant}
            type="button"
            onclick={() => setQuadrant(quadrant)}
          >
            <strong>{quadrantLabels[quadrant]}</strong>
            <span>{quadrantHints[quadrant]}</span>
          </button>
        {/each}
      </div>
      <div class="form-grid" style="margin-top:.8rem">
        <label class="field">
          <span class="label">Importance</span>
          <select class="select" bind:value={form.importance}>
            {#each [1, 2, 3, 4] as value (value)}
              <option value={value}>{value} · {importanceLabels[value]}</option>
            {/each}
          </select>
        </label>
        <label class="field">
          <span class="label">Urgency</span>
          <select class="select" bind:value={form.urgency}>
            {#each [1, 2, 3, 4] as value (value)}
              <option value={value}>{value} · {urgencyLabels[value]}</option>
            {/each}
          </select>
        </label>
      </div>
    </div>

    <label class="field" style="margin-top:.9rem">
      <span class="label">Notes</span>
      <textarea
        class="textarea"
        bind:value={form.notes}
        placeholder="Optional context, link, or next step…"
      ></textarea>
    </label>
    {#if form.kind === 'habit'}
      <p class="hint" style="margin-top:.5rem">
        New habits repeat daily. Manage habit targets in the Návyky tab.
      </p>
    {/if}
    {#if formError}<p class="alert alert-error" style="margin-top:.8rem">{formError}</p>{/if}
  </form>
  {#snippet footer()}
    {#if editingId !== null}
      <button class="btn btn-danger" type="button" onclick={() => void removeTask()} disabled={saving}>
        <Icon name="trash" size={14} />
        Delete
      </button>
      <span style="flex:1"></span>
    {/if}
    <button class="btn btn-ghost" type="button" onclick={() => (editorOpen = false)} disabled={saving}>
      Cancel
    </button>
    <button
      class="btn btn-primary"
      type="submit"
      form="task-form"
      disabled={saving || !form.title.trim()}
    >
      {saving ? 'Saving…' : editingId === null ? 'Create task' : 'Save changes'}
    </button>
  {/snippet}
</Modal>

<Modal
  open={goalEditorOpen}
  title="Edit goal"
  subtitle="Change the goal, its area, status and target date."
  onclose={() => (goalEditorOpen = false)}
>
  <form
    id="goal-form"
    onsubmit={(event) => {
      event.preventDefault();
      void saveGoal();
    }}
  >
    <div class="form-grid">
      <label class="field" style="grid-column:1 / -1">
        <span class="label">Title</span>
        <input class="input" bind:value={goalForm.title} placeholder="What do you want to achieve?" />
      </label>
      <label class="field">
        <span class="label">Area</span>
        <select class="select" bind:value={goalForm.area_id}>
          {#each areas as area (area.id)}
            <option value={area.id}>{area.name}</option>
          {/each}
        </select>
      </label>
      <label class="field">
        <span class="label">Status</span>
        <select class="select" bind:value={goalForm.status}>
          {#each Object.entries(goalStatusLabels) as [value, label] (value)}
            <option value={value}>{label}</option>
          {/each}
        </select>
      </label>
      <label class="field">
        <span class="label">Horizon <span class="hint">(optional)</span></span>
        <input class="input" bind:value={goalForm.horizon} placeholder="e.g. This year" />
      </label>
      <label class="field">
        <span class="label">Target date <span class="hint">(optional)</span></span>
        <input class="input" type="date" bind:value={goalForm.target_date} />
      </label>
    </div>
    <label class="field" style="margin-top:.9rem">
      <span class="label">Description <span class="hint">(optional)</span></span>
      <textarea class="textarea" bind:value={goalForm.description} placeholder="Why does this matter?"></textarea>
    </label>
    {#if goalFormError}<p class="alert alert-error" style="margin-top:.8rem">{goalFormError}</p>{/if}
  </form>
  {#snippet footer()}
    <button class="btn btn-danger" type="button" onclick={() => void removeGoal()} disabled={savingGoal}>
      <Icon name="trash" size={14} />
      Delete
    </button>
    <span style="flex:1"></span>
    <button class="btn btn-ghost" type="button" onclick={() => (goalEditorOpen = false)} disabled={savingGoal}>
      Cancel
    </button>
    <button class="btn btn-primary" type="submit" form="goal-form" disabled={savingGoal || !goalForm.title.trim()}>
      {savingGoal ? 'Saving…' : 'Save changes'}
    </button>
  {/snippet}
</Modal>

<Modal
  open={projectEditorOpen}
  title="Edit project"
  subtitle="Change the project, link it to a goal, and update its dates."
  onclose={() => (projectEditorOpen = false)}
>
  <form
    id="project-form"
    onsubmit={(event) => {
      event.preventDefault();
      void saveProject();
    }}
  >
    <div class="form-grid">
      <label class="field" style="grid-column:1 / -1">
        <span class="label">Title</span>
        <input class="input" bind:value={projectForm.title} placeholder="What are you building?" />
      </label>
      <label class="field">
        <span class="label">Area</span>
        <select class="select" bind:value={projectForm.area_id}>
          {#each areas as area (area.id)}
            <option value={area.id}>{area.name}</option>
          {/each}
        </select>
      </label>
      <label class="field">
        <span class="label">Goal <span class="hint">(optional)</span></span>
        <select class="select" bind:value={projectForm.goal_id}>
          <option value={null}>No goal</option>
          {#each goals as goal (goal.id)}
            <option value={goal.id}>{goal.title}</option>
          {/each}
        </select>
      </label>
      <label class="field">
        <span class="label">Status</span>
        <select class="select" bind:value={projectForm.status}>
          {#each Object.entries(projectStatusLabels) as [value, label] (value)}
            <option value={value}>{label}</option>
          {/each}
        </select>
      </label>
      <label class="field">
        <span class="label">Start date <span class="hint">(optional)</span></span>
        <input class="input" type="date" bind:value={projectForm.start_date} />
      </label>
      <label class="field">
        <span class="label">Target date <span class="hint">(optional)</span></span>
        <input class="input" type="date" bind:value={projectForm.target_date} />
      </label>
    </div>
    <label class="field" style="margin-top:.9rem">
      <span class="label">Description <span class="hint">(optional)</span></span>
      <textarea class="textarea" bind:value={projectForm.description} placeholder="Scope, outcome, next step…"></textarea>
    </label>
    {#if projectFormError}<p class="alert alert-error" style="margin-top:.8rem">{projectFormError}</p>{/if}
  </form>
  {#snippet footer()}
    <button class="btn btn-danger" type="button" onclick={() => void removeProject()} disabled={savingProject}>
      <Icon name="trash" size={14} />
      Delete
    </button>
    <span style="flex:1"></span>
    <button class="btn btn-ghost" type="button" onclick={() => (projectEditorOpen = false)} disabled={savingProject}>
      Cancel
    </button>
    <button class="btn btn-primary" type="submit" form="project-form" disabled={savingProject || !projectForm.title.trim()}>
      {savingProject ? 'Saving…' : 'Save changes'}
    </button>
  {/snippet}
</Modal>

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

  .capture-hint {
    margin: -0.35rem 0 0.9rem 2.4rem;
  }

  .capture-note {
    display: flex;
    align-items: center;
    gap: 0.55rem;
    margin-bottom: 1rem;
    padding: 0.6rem 0.8rem;
    border: 1px solid rgb(var(--sage) / 0.35);
    border-radius: 0.7rem;
    background: rgb(var(--sage) / 0.08);
    font-size: 0.76rem;
  }

  .capture-note span {
    flex: 1;
  }

  .priority-block {
    margin-top: 1rem;
  }

  .quadrant-choice {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 0.5rem;
    margin-top: 0.5rem;
  }

  .quadrant-choice-btn {
    display: flex;
    flex-direction: column;
    gap: 0.15rem;
    padding: 0.55rem 0.65rem;
    border: 1px solid rgb(var(--line));
    border-radius: 0.6rem;
    text-align: left;
    background: rgb(var(--surface));
    cursor: pointer;
  }

  .quadrant-choice-btn strong {
    font-size: 0.74rem;
    font-weight: 600;
  }

  .quadrant-choice-btn span {
    color: rgb(var(--muted));
    font-size: 0.64rem;
  }

  .quadrant-choice-btn:hover {
    border-color: rgb(var(--accent) / 0.5);
  }

  .quadrant-choice-btn.active {
    border-color: rgb(var(--accent));
    background: rgb(var(--accent) / 0.06);
    box-shadow: 0 0 0 2px rgb(var(--accent) / 0.12);
  }

  .completed-panel {
    margin-top: 1rem;
  }

  .completed-row strong {
    color: rgb(var(--muted));
    text-decoration: line-through;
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
    transition:
      border-color 140ms ease,
      background 140ms ease,
      box-shadow 140ms ease;
  }

  .quadrant-hint {
    margin-bottom: 0.7rem;
  }

  .quadrant.drag-over {
    border-color: rgb(var(--accent));
    background: rgb(var(--accent) / 0.06);
    box-shadow: 0 0 0 2px rgb(var(--accent) / 0.12);
  }

  .quadrant .task-row {
    cursor: grab;
  }

  .quadrant .task-row:active {
    cursor: grabbing;
  }

  .quadrant .task-row.dragging {
    opacity: 0.4;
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

  .clickable {
    cursor: pointer;
  }

  .clickable:hover {
    background: rgb(var(--paper) / 0.55);
  }

  .clickable:focus-visible {
    outline: 2px solid rgb(var(--accent));
    outline-offset: -2px;
    border-radius: 0.45rem;
  }

  :global(.table tbody tr.clickable) {
    cursor: pointer;
  }

  :global(.table tbody tr.clickable:hover td) {
    background: rgb(var(--paper) / 0.55);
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

  .board-hint {
    margin-bottom: 0.7rem;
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
    transition:
      border-color 140ms ease,
      background 140ms ease,
      box-shadow 140ms ease;
  }

  .board-column.drag-over {
    border-color: rgb(var(--accent));
    background: rgb(var(--accent) / 0.06);
    box-shadow: 0 0 0 2px rgb(var(--accent) / 0.12);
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
    cursor: grab;
  }

  .board-card:active {
    cursor: grabbing;
  }

  .board-card.dragging {
    opacity: 0.4;
  }

  .board-card strong {
    font-size: 0.74rem;
    font-weight: 550;
  }

  .board-empty {
    margin: 0.2rem 0 0;
    padding: 0.5rem;
    border: 1px dashed rgb(var(--line));
    border-radius: 0.5rem;
    color: rgb(var(--muted));
    font-size: 0.66rem;
    text-align: center;
  }

  @media (max-width: 940px) {
    .quadrants {
      grid-template-columns: minmax(0, 1fr);
    }
  }

  @media (max-width: 620px) {
    .quadrant-choice {
      grid-template-columns: minmax(0, 1fr);
    }

    .capture-hint {
      margin-left: 0;
    }
  }
</style>
