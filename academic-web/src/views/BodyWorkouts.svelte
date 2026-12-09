<script lang="ts">
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import BodyTabs from '../lib/components/BodyTabs.svelte';
  import { api, errorMessage } from '../lib/api';
  import { formatDateTime } from '../lib/format';
  import {
    formatWorkoutDistance,
    formatWorkoutDuration,
    prLabels,
  } from '../lib/body';
  import type { BodyWorkout, BodyWorkoutKind } from '../lib/types';

  const kinds: BodyWorkoutKind[] = ['judo', 'run', 'bike', 'swim', 'strength', 'walk', 'other'];

  function nowLocal(): string {
    const now = new Date(Date.now() - new Date().getTimezoneOffset() * 60_000);
    return now.toISOString().slice(0, 16);
  }

  let kindFilter = $state('');
  let from = $state('');
  let to = $state('');
  let limit = $state(100);
  let workouts = $state<BodyWorkout[]>([]);
  let loading = $state(true);
  let error = $state('');
  let busy = $state<string | null>(null);
  let reloadToken = $state(0);

  let newTitle = $state('');
  let newKind = $state<BodyWorkoutKind>('judo');
  let newStarted = $state(nowLocal());
  let newDuration = $state('');
  let newDistance = $state('');
  let newRpe = $state('');
  let newLoad = $state('');
  let newPr = $state('');
  let newPlan = $state('');
  let newNotes = $state('');

  let editingId = $state<number | null>(null);
  let editRpe = $state('');
  let editLoad = $state('');
  let editPr = $state('');
  let editNotes = $state('');

  const totalMinutes = $derived(
    workouts.reduce((total, workout) => total + (workout.duration_min ?? 0), 0),
  );
  const totalLoad = $derived(
    workouts.reduce((total, workout) => total + (workout.training_load ?? 0), 0),
  );

  async function load(): Promise<void> {
    loading = true;
    error = '';
    try {
      const result = await api.listBodyWorkouts({
        kind: kindFilter || undefined,
        from: from || undefined,
        to: to || undefined,
        limit,
      });
      workouts = [...(result.workouts ?? [])].sort((a, b) =>
        b.started_at.localeCompare(a.started_at),
      );
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      loading = false;
    }
  }

  $effect(() => {
    void reloadToken;
    void kindFilter;
    void from;
    void to;
    void limit;
    void load();
  });

  function prList(value: string): string[] {
    return value
      .split(',')
      .map((part) => part.trim())
      .filter(Boolean);
  }

  /** The API stores pr_json as a JSON object; truthy keys render as PR badges. */
  function prMap(value: string): Record<string, boolean> {
    return Object.fromEntries(prList(value).map((label) => [label, true]));
  }

  async function addWorkout(): Promise<void> {
    if (!newTitle.trim()) return;
    busy = 'add';
    error = '';
    try {
      const duration = Number(newDuration) || 0;
      const started = newStarted ? new Date(newStarted).toISOString() : undefined;
      await api.createBodyWorkout({
        kind: newKind,
        title: newTitle.trim(),
        started_at: started,
        ended_at: started && duration > 0 ? new Date(Date.parse(started) + duration * 60_000).toISOString() : null,
        duration_min: duration || null,
        distance_m: Number(newDistance) || null,
        rpe: Number(newRpe) || null,
        training_load: Number(newLoad) || null,
        pr: prMap(newPr),
        plan_ref: newPlan.trim() || null,
        notes: newNotes.trim() || null,
      });
      newTitle = '';
      newDuration = '';
      newDistance = '';
      newRpe = '';
      newLoad = '';
      newPr = '';
      newPlan = '';
      newNotes = '';
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  function startEdit(workout: BodyWorkout): void {
    editingId = workout.id;
    editRpe = workout.rpe != null ? String(workout.rpe) : '';
    editLoad = workout.training_load != null ? String(workout.training_load) : '';
    editPr = prLabels(workout.pr).join(', ');
    editNotes = workout.notes ?? '';
  }

  async function saveEdit(): Promise<void> {
    if (editingId === null) return;
    busy = `edit-${editingId}`;
    error = '';
    try {
      await api.updateBodyWorkout(editingId, {
        rpe: editRpe ? Number(editRpe) : null,
        training_load: editLoad ? Number(editLoad) : null,
        pr: prMap(editPr),
        notes: editNotes.trim() || null,
      });
      editingId = null;
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function remove(workout: BodyWorkout): Promise<void> {
    busy = `delete-${workout.id}`;
    error = '';
    try {
      await api.deleteBodyWorkout(workout.id);
      if (editingId === workout.id) editingId = null;
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }
</script>

<PageHeader
  eyebrow="Tělo · Body"
  title="Tréninky."
  lede="Log judo, runs, strength and everything between — with RPE, training load, plan reference and personal records."
>
  <button class="btn btn-secondary" type="button" onclick={() => (reloadToken += 1)} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <a class="btn btn-primary" href="#/body">
    <Icon name="chart" size={15} />
    Přehled
  </a>
</PageHeader>

<BodyTabs />

{#if error}
  <div class="alert alert-error" role="alert" style="margin-bottom:1rem">
    <Icon name="alert" size={17} />
    <span>{error}</span>
    <button class="btn btn-sm btn-ghost" style="margin-left:auto" type="button" onclick={() => (reloadToken += 1)}>
      Retry
    </button>
  </div>
{/if}

<section class="grid grid-3 facts" aria-label="Workout totals">
  <div class="panel fact"><div class="eyebrow">Sessions</div><strong>{workouts.length}</strong></div>
  <div class="panel fact"><div class="eyebrow">Duration</div><strong>{formatWorkoutDuration(totalMinutes)}</strong></div>
  <div class="panel fact"><div class="eyebrow">Training load</div><strong>{Math.round(totalLoad)}</strong></div>
</section>

<div class="workout-grid">
  <section class="panel" aria-label="Quick add workout">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Quick add</div>
        <h2 style="margin-top:.3rem">Nový trénink · New workout</h2>
      </div>
    </div>
    <div class="panel-body">
      <div class="inline-form">
        <input
          class="input"
          type="text"
          aria-label="Workout title"
          placeholder="Judo, tempo run…"
          bind:value={newTitle}
          onkeydown={(event) => {
            if (event.key === 'Enter') void addWorkout();
          }}
        />
        <select class="select compact" aria-label="Workout kind" bind:value={newKind}>
          {#each kinds as kind (kind)}<option value={kind}>{kind}</option>{/each}
        </select>
      </div>
      <div class="inline-form">
        <input class="input datetime" type="datetime-local" aria-label="Started at" bind:value={newStarted} />
        <input class="input short" type="number" aria-label="Duration in minutes" placeholder="min" bind:value={newDuration} />
      </div>
      <div class="inline-form">
        <input class="input short" type="number" aria-label="Distance in metres" placeholder="m" bind:value={newDistance} />
        <input class="input short" type="number" aria-label="RPE 1-10" placeholder="RPE" bind:value={newRpe} />
        <input class="input short" type="number" aria-label="Training load" placeholder="load" bind:value={newLoad} />
      </div>
      <div class="inline-form">
        <input class="input" type="text" aria-label="Personal records" placeholder="PRs, comma separated" bind:value={newPr} />
      </div>
      <div class="inline-form">
        <input class="input" type="text" aria-label="Plan reference" placeholder="Plan · reference" bind:value={newPlan} />
      </div>
      <div class="inline-form">
        <input class="input" type="text" aria-label="Notes" placeholder="Poznámky · Notes…" bind:value={newNotes} />
      </div>
      <button class="btn btn-primary btn-sm" type="button" disabled={busy === 'add' || !newTitle.trim()} onclick={addWorkout}>
        <Icon name="plus" size={14} />
        Přidat trénink
      </button>
    </div>
  </section>

  <section class="panel" aria-label="Workout filters">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Filtry · Filters</div>
        <h2 style="margin-top:.3rem">Historie · History</h2>
      </div>
    </div>
    <div class="panel-body">
      <div class="inline-form">
        <select class="select" aria-label="Kind filter" bind:value={kindFilter}>
          <option value="">Všechny druhy · All kinds</option>
          {#each kinds as kind (kind)}<option value={kind}>{kind}</option>{/each}
        </select>
        <select class="select compact" aria-label="Limit" bind:value={limit}>
          <option value={50}>50</option>
          <option value={100}>100</option>
          <option value={200}>200</option>
        </select>
      </div>
      <div class="inline-form">
        <input class="input date" type="date" aria-label="From date" bind:value={from} />
        <span class="muted">–</span>
        <input class="input date" type="date" aria-label="To date" bind:value={to} />
      </div>
      <p class="hint">Training load and PRs can be updated inline in the table.</p>
    </div>
  </section>
</div>

<section class="panel" aria-label="Workout log">
  <div class="panel-header">
    <div>
      <div class="eyebrow">Log</div>
      <h2 style="margin-top:.3rem">Záznamy · {workouts.length}</h2>
    </div>
    <span class="badge badge-accent">{Math.round(totalLoad)} load</span>
  </div>
  <div class="panel-body tight">
    {#if loading}
      <div class="skeleton" style="height:14rem"></div>
    {:else if workouts.length === 0}
      <p class="muted" style="padding:1rem 0">No workouts in this range.</p>
    {:else}
      <div class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th>When</th><th>Kind</th><th>Title</th><th class="num">Time</th>
              <th class="num">Distance</th><th class="num">RPE</th><th class="num">Load</th>
              <th>PR</th><th></th>
            </tr>
          </thead>
          <tbody>
            {#each workouts as workout (workout.id)}
              <tr>
                <td class="mono">{formatDateTime(workout.started_at)}</td>
                <td><span class="badge">{workout.kind}</span></td>
                <td>
                  <strong>{workout.title}</strong>
                  {#if workout.plan_ref}<span class="muted plan"> · {workout.plan_ref}</span>{/if}
                  {#if workout.notes}<span class="muted plan"> · {workout.notes}</span>{/if}
                </td>
                <td class="num mono">{formatWorkoutDuration(workout.duration_min)}</td>
                <td class="num mono">{formatWorkoutDistance(workout.distance_m)}</td>
                <td class="num mono">{workout.rpe ?? '—'}</td>
                <td class="num mono">{workout.training_load ?? '—'}</td>
                <td>
                  {#each prLabels(workout.pr) as label (label)}
                    <span class="badge badge-sage">{label}</span>
                  {/each}
                </td>
                <td class="actions">
                  <button class="btn btn-sm btn-ghost" type="button" onclick={() => startEdit(workout)}>Edit</button>
                  <button class="btn btn-sm btn-ghost" type="button" disabled={busy === `delete-${workout.id}`} onclick={() => void remove(workout)}>
                    <Icon name="trash" size={13} />
                  </button>
                </td>
              </tr>
              {#if editingId === workout.id}
                <tr class="edit-row">
                  <td colspan="9">
                    <div class="inline-form">
                      <input class="input short" type="number" aria-label="Edit RPE" placeholder="RPE" bind:value={editRpe} />
                      <input class="input short" type="number" aria-label="Edit training load" placeholder="load" bind:value={editLoad} />
                      <input class="input" type="text" aria-label="Edit personal records" placeholder="PRs, comma separated" bind:value={editPr} />
                      <input class="input" type="text" aria-label="Edit notes" placeholder="Notes" bind:value={editNotes} />
                      <button class="btn btn-primary btn-sm" type="button" disabled={busy === `edit-${workout.id}`} onclick={() => void saveEdit()}>Save</button>
                      <button class="btn btn-ghost btn-sm" type="button" onclick={() => (editingId = null)}>Cancel</button>
                    </div>
                  </td>
                </tr>
              {/if}
            {/each}
          </tbody>
        </table>
      </div>
    {/if}
  </div>
</section>

<style>
  .facts {
    margin-bottom: 1rem;
  }

  .fact {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    padding: 0.9rem 1.1rem;
  }

  .fact strong {
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1.5rem;
    font-weight: 500;
  }

  .workout-grid {
    display: grid;
    grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr);
    gap: 1rem;
    align-items: start;
    margin-bottom: 1rem;
  }

  .inline-form {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.5rem;
    margin-bottom: 0.55rem;
  }

  .inline-form .input:first-child,
  .inline-form .select:first-child {
    flex: 1;
    min-width: 0;
  }

  .inline-form .short {
    width: 6rem;
  }

  .inline-form .compact {
    width: 7rem;
  }

  .inline-form .datetime {
    width: 13rem;
  }

  .inline-form .date {
    width: 11rem;
  }

  .hint {
    color: rgb(var(--muted));
    font-size: 0.66rem;
  }

  .plan {
    font-size: 0.66rem;
  }

  .actions {
    display: flex;
    gap: 0.25rem;
    white-space: nowrap;
  }

  .edit-row td {
    background: rgb(var(--line) / 0.08);
  }

  .edit-row .inline-form .input {
    flex: 1;
  }

  @media (max-width: 1100px) {
    .workout-grid {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
