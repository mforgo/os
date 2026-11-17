<script lang="ts">
  import { onMount } from 'svelte';
  import EmptyState from '../lib/components/EmptyState.svelte';
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import { api, errorMessage } from '../lib/api';
  import type { Commitment, StudyItem, TodayPayload } from '../lib/types';

  let loading = $state(true);
  let error = $state('');
  let data = $state<TodayPayload | null>(null);
  let captureTitle = $state('');
  let capturing = $state(false);
  let busy = $state<string | null>(null);

  const now = new Date();
  const hour = now.getHours();
  const greeting = hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening';
  const todayLabel = new Intl.DateTimeFormat(undefined, {
    weekday: 'long',
    month: 'long',
    day: 'numeric',
  }).format(now);

  type PlanBlock = Exclude<TodayPayload['plan'], { error: string }>;
  type HabitsBlock = Exclude<TodayPayload['habits'], { error: string }>;

  const planBlock = $derived<PlanBlock | null>(
    data?.plan && 'error' in data.plan ? null : (data?.plan as PlanBlock | null),
  );
  const habitsBlock = $derived<HabitsBlock | null>(
    data?.habits && 'error' in data.habits ? null : (data?.habits as HabitsBlock | null),
  );
  const deadlines = $derived(Array.isArray(data?.deadlines) ? data.deadlines : []);
  const studyItems = $derived(
    data?.study && 'items' in data.study ? data.study.items.slice(0, 8) : [],
  );
  const inboxCount = $derived(typeof data?.inbox_count === 'number' ? data.inbox_count : 0);
  const notifications = $derived(Array.isArray(data?.notifications) ? data.notifications.slice(0, 5) : []);
  const pendingBlocks = $derived(
    data
      ? ([
          ['Calendar', data.events.status],
          ['Tělo · Body', data.body.status],
          ['Peníze · Money', data.money.status],
          ['Deník · Journal', data.journal.status],
        ] as [string, string][])
          .filter(([, status]) => status === 'pending')
          .map(([label]) => label)
      : [],
  );

  async function load(): Promise<void> {
    loading = true;
    error = '';
    try {
      data = await api.getToday();
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      loading = false;
    }
  }

  async function capture(): Promise<void> {
    const title = captureTitle.trim();
    if (!title) return;
    capturing = true;
    error = '';
    try {
      await api.createCommitment({ title });
      captureTitle = '';
      await load();
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      capturing = false;
    }
  }

  async function finish(item: Commitment): Promise<void> {
    busy = `plan-${item.id}`;
    try {
      await api.completeCommitment(item.id);
      await load();
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function finishStudy(item: StudyItem): Promise<void> {
    busy = item.id;
    try {
      await api.completeStudyItem(item.id);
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
  eyebrow={todayLabel}
  title={`${greeting}.`}
  lede="One calm view of what needs you today — planned, studied and captured in a single place."
>
  <button class="btn btn-secondary" type="button" onclick={load} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <a class="btn btn-primary" href="#/plan">
    <Icon name="check" size={15} />
    Open Plán
  </a>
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

<section class="capture" aria-label="Quick capture">
  <Icon name="plus" size={17} />
  <input
    class="input"
    type="text"
    bind:value={captureTitle}
    placeholder="Capture anything — just a title is enough…"
    aria-label="Quick capture"
    onkeydown={(event) => {
      if (event.key === 'Enter') void capture();
    }}
  />
  <button class="btn btn-primary btn-sm" type="button" onclick={capture} disabled={capturing || !captureTitle.trim()}>
    {capturing ? 'Adding…' : 'Capture'}
  </button>
</section>

{#if loading}
  <div class="stack">
    <div class="skeleton" style="height:8rem"></div>
    <div class="grid grid-3">
      {#each [0, 1, 2] as slot (slot)}
        <div class="skeleton" style="height:12rem"></div>
      {/each}
    </div>
  </div>
{:else if data}
  <section class="grid grid-3 summary" aria-label="Today at a glance">
    <div class="panel stat">
      <div class="eyebrow">Due today</div>
      <strong>{planBlock?.today.length ?? 0}</strong>
      <span class="muted">planned commitments</span>
    </div>
    <div class="panel stat">
      <div class="eyebrow">Overdue</div>
      <strong class:warn={(planBlock?.overdue.length ?? 0) > 0}>
        {planBlock?.overdue.length ?? 0}
      </strong>
      <span class="muted">carried over</span>
    </div>
    <div class="panel stat">
      <div class="eyebrow">Inbox</div>
      <strong>{inboxCount}</strong>
      <span class="muted">waiting for triage</span>
    </div>
  </section>

  <section class="grid grid-2" aria-label="Commitments">
    <div class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Priority</div>
          <h2 style="margin-top:.3rem">Today · Dnes</h2>
        </div>
        <a class="btn btn-sm btn-ghost" href="#/plan">
          Plán
          <Icon name="arrow-right" size={14} />
        </a>
      </div>
      <div class="panel-body tight">
        {#if !planBlock || planBlock.today.length === 0}
          <p class="muted" style="padding:1rem 0">Nothing scheduled for today. Capture something above.</p>
        {:else}
          {#each planBlock.today as item (item.id)}
            <div class="task-row">
              <button
                class="check-btn"
                type="button"
                aria-label={`Complete ${item.title}`}
                disabled={busy === `plan-${item.id}`}
                onclick={() => finish(item)}
              >
                <Icon name="check" size={14} />
              </button>
              <div class="task-copy">
                <strong>{item.title}</strong>
                <span class="muted">
                  {item.area_id === 1 ? 'Inbox' : `Area ${item.area_id}`}
                  · {item.quadrant} · {item.priority_score}
                </span>
              </div>
              {#if item.overdue}<span class="badge badge-rose">overdue</span>{/if}
            </div>
          {/each}
        {/if}
      </div>
    </div>

    <div class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Carried over</div>
          <h2 style="margin-top:.3rem">Overdue</h2>
        </div>
      </div>
      <div class="panel-body tight">
        {#if !planBlock || planBlock.overdue.length === 0}
          <p class="muted" style="padding:1rem 0">Nothing slipped through. Nice.</p>
        {:else}
          {#each planBlock.overdue as item (item.id)}
            <div class="task-row">
              <button
                class="check-btn"
                type="button"
                aria-label={`Complete ${item.title}`}
                disabled={busy === `plan-${item.id}`}
                onclick={() => finish(item)}
              >
                <Icon name="check" size={14} />
              </button>
              <div class="task-copy">
                <strong>{item.title}</strong>
                <span class="muted">{item.due_date ?? 'no date'} · {item.quadrant}</span>
              </div>
            </div>
          {/each}
        {/if}
      </div>
    </div>
  </section>

  <section class="grid grid-2" aria-label="Habits and deadlines">
    <div class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Návyky</div>
          <h2 style="margin-top:.3rem">Habits</h2>
        </div>
        <a class="btn btn-sm btn-ghost" href="#/plan">All habits</a>
      </div>
      <div class="panel-body tight">
        {#if !habitsBlock || habitsBlock.habits.length === 0}
          <p class="muted" style="padding:1rem 0">
            No habits yet. Add one in Plán to start tracking streaks.
          </p>
        {:else}
          {#each habitsBlock.habits as habit (habit.id)}
            <div class="habit-row">
              <div class="task-copy">
                <strong>{habit.title}</strong>
                <span class="muted">
                  streak {habit.streak}d · {habit.done}/{habit.expected} done
                </span>
              </div>
              <span class="badge badge-sage">
                {habit.adherence === null ? '—' : `${Math.round(habit.adherence * 100)}%`}
              </span>
            </div>
          {/each}
        {/if}
      </div>
    </div>

    <div class="panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Next 14 days</div>
          <h2 style="margin-top:.3rem">Deadlines</h2>
        </div>
        <a class="btn btn-sm btn-ghost" href="#/study">Studium</a>
      </div>
      <div class="panel-body tight">
        {#if deadlines.length === 0 && studyItems.length === 0}
          <p class="muted" style="padding:1rem 0">No deadlines in sight.</p>
        {:else}
          {#each deadlines.slice(0, 8) as item (`${item.source}-${item.id}`)}
            <div class="task-row">
              <Icon name={item.source === 'study' ? 'graduation' : 'calendar'} size={15} />
              <div class="task-copy">
                <strong>{item.title}</strong>
                <span class="muted">{item.due_date ?? 'no date'} · {item.source}</span>
              </div>
            </div>
          {/each}
          {#each studyItems.filter((item) => !item.completed).slice(0, 5) as item (item.id)}
            <div class="task-row">
              <button
                class="check-btn"
                type="button"
                aria-label={`Complete ${item.title}`}
                disabled={busy === item.id}
                onclick={() => finishStudy(item)}
              >
                <Icon name="check" size={14} />
              </button>
              <div class="task-copy">
                <strong>{item.title}</strong>
                <span class="muted">{item.course_code ?? 'study'} · {item.due_date ?? 'no date'}</span>
              </div>
            </div>
          {/each}
        {/if}
      </div>
    </div>
  </section>

  <section class="panel upcoming" aria-label="Later phases">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Coming next</div>
        <h2 style="margin-top:.3rem">The rest of your life</h2>
      </div>
      <a class="btn btn-sm btn-ghost" href="#/plan">
        Open Plán
        <Icon name="arrow-right" size={14} />
      </a>
    </div>
    <div class="panel-body">
      <div class="pending-list">
        {#each pendingBlocks as label (label)}
          <span class="chip">{label} · later phase</span>
        {/each}
      </div>
      {#if notifications.length > 0}
        <div class="notice-list">
          {#each notifications as notice (notice.id)}
            <div class="notice-row">
              <Icon name={notice.channel === 'email' ? 'external' : 'alert'} size={14} />
              <span>{notice.title}</span>
              <span class="muted">{notice.status}</span>
            </div>
          {/each}
        </div>
      {/if}
    </div>
  </section>
{:else}
  <div class="panel">
    <EmptyState
      title="Today is unavailable."
      description="The dashboard could not be loaded. Try refreshing."
      icon="alert"
    />
  </div>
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

  .stat strong.warn {
    color: rgb(var(--rose));
  }

  .stat .muted {
    font-size: 0.7rem;
  }

  .task-row,
  .habit-row,
  .notice-row {
    display: flex;
    align-items: center;
    gap: 0.7rem;
    padding: 0.62rem 0.1rem;
    border-bottom: 1px solid rgb(var(--line) / 0.55);
  }

  .task-row:last-child,
  .habit-row:last-child,
  .notice-row:last-child {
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
    transition:
      color 140ms ease,
      border-color 140ms ease,
      background 140ms ease;
  }

  .check-btn:hover:not(:disabled) {
    border-color: rgb(var(--sage));
    color: rgb(var(--sage));
    background: rgb(var(--sage) / 0.1);
  }

  .check-btn:disabled {
    opacity: 0.5;
    cursor: default;
  }

  .upcoming {
    margin-top: 1rem;
  }

  .pending-list {
    display: flex;
    flex-wrap: wrap;
    gap: 0.45rem;
    margin-bottom: 0.9rem;
  }

  .notice-row {
    font-size: 0.72rem;
  }

  .notice-row .muted {
    margin-left: auto;
    font-size: 0.62rem;
  }
</style>
