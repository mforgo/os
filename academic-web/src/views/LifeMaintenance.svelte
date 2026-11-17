<script lang="ts">
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import LifeTabs from '../lib/components/LifeTabs.svelte';
  import { api, errorMessage } from '../lib/api';
  import {
    MAINTENANCE_STATUSES,
    MAINTENANCE_TARGET_TYPES,
    dueBadge,
    lifeToday,
    maintenanceStatusLabel,
    maintenanceTargetLabel,
  } from '../lib/life';
  import type { MaintenanceRule } from '../lib/types';

  let targetTypeFilter = $state('');
  let statusFilter = $state('');
  let rules = $state<MaintenanceRule[]>([]);
  let loading = $state(true);
  let error = $state('');
  let busy = $state<string | null>(null);
  let reloadToken = $state(0);

  let addOpen = $state(false);
  let newTargetType = $state('home');
  let newTargetId = $state('');
  let newTitle = $state('');
  let newInterval = $state('');
  let newLastDone = $state('');
  let newNotes = $state('');
  let newEnabled = $state(true);

  function optionalInt(value: string): number | null {
    if (!value.trim()) return null;
    const parsed = Number(value);
    return Number.isFinite(parsed) && parsed >= 1 ? Math.trunc(parsed) : null;
  }

  async function load(): Promise<void> {
    loading = true;
    error = '';
    try {
      const result = await api.listMaintenance({
        target_type: targetTypeFilter || undefined,
        status: statusFilter || undefined,
      });
      rules = result.rules ?? [];
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      loading = false;
    }
  }

  $effect(() => {
    void reloadToken;
    void targetTypeFilter;
    void statusFilter;
    void load();
  });

  async function add(): Promise<void> {
    if (!newTitle.trim() || !newInterval.trim()) return;
    busy = 'add';
    error = '';
    try {
      await api.createMaintenanceRule({
        target_type: newTargetType,
        target_id: optionalInt(newTargetId),
        title: newTitle.trim(),
        interval_days: Math.max(1, Number(newInterval)),
        last_done_on: newLastDone || null,
        notes: newNotes.trim() || null,
        enabled: newEnabled,
      });
      newTargetId = '';
      newTitle = '';
      newInterval = '';
      newLastDone = '';
      newNotes = '';
      addOpen = false;
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  /** last_done_on=today is the single write; next_due_on is derived server-side. */
  async function markDone(rule: MaintenanceRule): Promise<void> {
    busy = `done-${rule.id}`;
    error = '';
    try {
      await api.updateMaintenanceRule(rule.id, { last_done_on: lifeToday() });
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }

  async function remove(rule: MaintenanceRule): Promise<void> {
    busy = `delete-${rule.id}`;
    error = '';
    try {
      await api.deleteMaintenanceRule(rule.id);
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = null;
    }
  }
</script>

<PageHeader
  eyebrow="Život · Life"
  title="Údržba."
  lede="Recurring care for the home, the car and everything else — marking done advances the next due date."
>
  <button class="btn btn-secondary" type="button" onclick={() => (reloadToken += 1)} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <button class="btn btn-primary" type="button" onclick={() => (addOpen = !addOpen)}>
    <Icon name="plus" size={15} />
    Nové pravidlo · Add rule
  </button>
</PageHeader>

<LifeTabs />

{#if error}
  <div class="alert alert-error" role="alert" style="margin-bottom:1rem">
    <Icon name="alert" size={17} />
    <span>{error}</span>
    <button class="btn btn-sm btn-ghost" style="margin-left:auto" type="button" onclick={() => (reloadToken += 1)}>
      Retry
    </button>
  </div>
{/if}

{#if addOpen}
  <section class="panel" aria-label="Quick add maintenance rule">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Quick add</div>
        <h2 style="margin-top:.3rem">Nové pravidlo · New rule</h2>
      </div>
      <button class="icon-btn" type="button" aria-label="Close form" onclick={() => (addOpen = false)}>
        <Icon name="x" size={16} />
      </button>
    </div>
    <div class="panel-body">
      <div class="form-grid">
        <div class="field">
          <span class="label">Název · Title *</span>
          <input class="input" type="text" aria-label="Rule title" placeholder="Oil change" bind:value={newTitle} />
        </div>
        <div class="field">
          <span class="label">Cíl · Target type</span>
          <select class="select" aria-label="Target type" bind:value={newTargetType}>
            {#each MAINTENANCE_TARGET_TYPES as target (target)}
              <option value={target}>{maintenanceTargetLabel(target)}</option>
            {/each}
          </select>
        </div>
        <div class="field">
          <span class="label">ID cíle · Target ID</span>
          <input class="input" type="number" min="1" aria-label="Target ID" placeholder="Optional" bind:value={newTargetId} />
        </div>
        <div class="field">
          <span class="label">Interval (dny) · Interval (days) *</span>
          <input class="input" type="number" min="1" aria-label="Interval days" placeholder="180" bind:value={newInterval} />
        </div>
        <div class="field">
          <span class="label">Naposledy · Last done on</span>
          <input class="input" type="date" aria-label="Last done on" bind:value={newLastDone} />
        </div>
        <div class="field">
          <span class="label">Poznámky · Notes</span>
          <input class="input" type="text" aria-label="Notes" placeholder="Notes" bind:value={newNotes} />
        </div>
      </div>
      <div class="form-actions">
        <label class="check">
          <input type="checkbox" aria-label="Rule enabled" bind:checked={newEnabled} />
          Zapnuté · Enabled
        </label>
        <button class="btn btn-primary btn-sm" type="button" disabled={busy === 'add' || !newTitle.trim() || !newInterval.trim()} onclick={() => void add()}>
          <Icon name="plus" size={14} />
          Přidat · Add
        </button>
        <span class="hint">next_due_on is computed from last_done_on + interval_days.</span>
      </div>
    </div>
  </section>
{/if}

<section class="panel" aria-label="Maintenance filters">
  <div class="panel-body filters">
    <select class="select" aria-label="Target type filter" bind:value={targetTypeFilter}>
      <option value="">Všechny cíle · All targets</option>
      {#each MAINTENANCE_TARGET_TYPES as target (target)}
        <option value={target}>{maintenanceTargetLabel(target)}</option>
      {/each}
    </select>
    <select class="select" aria-label="Status filter" bind:value={statusFilter}>
      <option value="">Všechny stavy · All statuses</option>
      {#each MAINTENANCE_STATUSES as status (status)}
        <option value={status}>{maintenanceStatusLabel(status)}</option>
      {/each}
    </select>
    <span class="badge">{rules.length} rules</span>
  </div>
</section>

<section class="panel" aria-label="Maintenance rules">
  <div class="panel-header">
    <div>
      <div class="eyebrow">Pravidla · Rules</div>
      <h2 style="margin-top:.3rem">Údržba · {rules.length}</h2>
    </div>
    <span class="hint">Marking done sends today's date and recomputes the next due date.</span>
  </div>
  <div class="panel-body tight">
    {#if loading}
      <div class="skeleton" style="height:14rem"></div>
    {:else if rules.length === 0}
      <p class="muted" style="padding:1rem 0">No maintenance rules match these filters.</p>
    {:else}
      <div class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th>Název · Title</th><th>Cíl · Target</th><th>Interval</th>
              <th>Naposledy · Last done</th><th>Termín · Next due</th><th></th>
            </tr>
          </thead>
          <tbody>
            {#each rules as rule (rule.id)}
              {@const badge = dueBadge(rule.next_due_on)}
              <tr>
                <td>
                  <strong>{rule.title}</strong>
                  {#if rule.notes}<div class="muted small wrap">{rule.notes}</div>{/if}
                </td>
                <td>
                  <span class="badge">{maintenanceTargetLabel(rule.target_type)}</span>
                  {#if rule.target_id}<span class="muted small">#{rule.target_id}</span>{/if}
                </td>
                <td class="mono dates">{rule.interval_days} d</td>
                <td class="mono dates">{rule.last_done_on ?? '—'}</td>
                <td>
                  <div class="due-cell">
                    <span class="mono dates">{rule.next_due_on ?? '—'}</span>
                    <span class={badge.className}>{badge.label}</span>
                    <span class="badge" class:badge-sage={rule.enabled} class:badge-rose={!rule.enabled}>
                      {rule.enabled ? 'Aktivní · On' : 'Pozastaveno · Off'}
                    </span>
                  </div>
                </td>
                <td class="actions">
                  <button
                    class="btn btn-sm btn-secondary"
                    type="button"
                    disabled={busy === `done-${rule.id}`}
                    onclick={() => void markDone(rule)}
                  >
                    <Icon name="check" size={13} />
                    Hotovo · Done
                  </button>
                  <button
                    class="btn btn-sm btn-ghost"
                    type="button"
                    aria-label={`Delete ${rule.title}`}
                    disabled={busy === `delete-${rule.id}`}
                    onclick={() => void remove(rule)}
                  >
                    <Icon name="trash" size={13} />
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

<style>
  .filters {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.6rem;
  }

  .filters .select {
    width: 14rem;
  }

  .form-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.75rem;
    margin-top: 0.9rem;
  }

  .hint,
  .small {
    font-size: 0.66rem;
  }

  .due-cell {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 0.2rem;
    min-width: 9rem;
  }

  .dates {
    color: rgb(var(--muted));
    font-size: 0.62rem;
    white-space: nowrap;
  }

  .wrap {
    max-width: 16rem;
    overflow-wrap: anywhere;
  }

  .actions {
    display: flex;
    gap: 0.25rem;
    white-space: nowrap;
  }
</style>
