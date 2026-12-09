<script lang="ts">
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import BodyTabs from '../lib/components/BodyTabs.svelte';
  import { api, errorMessage } from '../lib/api';
  import { formatDate, toDayKey } from '../lib/format';
  import { BODY_METRICS, BODY_METRIC_KEYS, formatMeasurementValue, isBodyMetricKey } from '../lib/body';
  import type { BodyMeasurement, BodyMeasurementKind } from '../lib/types';

  const today = toDayKey(new Date());

  let kindFilter = $state('');
  let from = $state('');
  let to = $state('');
  let limit = $state(100);
  let measurements = $state<BodyMeasurement[]>([]);
  let loading = $state(true);
  let error = $state('');
  let busy = $state(false);
  let reloadToken = $state(0);

  let newKind = $state<BodyMeasurementKind>('weight_kg');
  let newValue = $state('');
  let newUnit = $state('kg');
  let newDate = $state(today);
  let newNote = $state('');

  const isTextKind = $derived(newKind === 'blood_pressure');

  function defaultUnit(kind: BodyMeasurementKind): string {
    if (isBodyMetricKey(kind) && kind !== 'blood_pressure') return BODY_METRICS[kind].unit;
    return '';
  }

  /** Remember the unit and kind from the last entry, so daily capture is one form. */
  function chooseKind(kind: BodyMeasurementKind): void {
    newKind = kind;
    const last = measurements.find((row) => row.kind === kind);
    newUnit = last?.unit ?? defaultUnit(kind);
  }

  async function load(): Promise<void> {
    loading = true;
    error = '';
    try {
      const result = await api.listBodyMeasurements({
        kind: kindFilter || undefined,
        from: from || undefined,
        to: to || undefined,
        limit,
      });
      measurements = [...(result.measurements ?? [])].sort((a, b) =>
        b.recorded_at.localeCompare(a.recorded_at),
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

  async function addMeasurement(): Promise<void> {
    if (!newValue.trim()) return;
    busy = true;
    error = '';
    try {
      const numeric = Number(newValue);
      await api.createBodyMeasurement({
        kind: newKind,
        value_num: isTextKind ? null : Number.isFinite(numeric) ? numeric : null,
        value_text: isTextKind ? newValue.trim() : null,
        unit: newUnit.trim() || null,
        recorded_date: newDate || undefined,
        recorded_at: newDate ? `${newDate}T12:00:00` : undefined,
        note: newNote.trim() || null,
      });
      newValue = '';
      newNote = '';
      reloadToken += 1;
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      busy = false;
    }
  }
</script>

<PageHeader
  eyebrow="Tělo · Body"
  title="Měření."
  lede="One form for every metric: sleep, mood, energy, weight, steps, resting HR and HRV. Units and kinds are remembered from your last entry."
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

<div class="measurement-grid">
  <section class="panel" aria-label="Quick add measurement">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Quick add</div>
        <h2 style="margin-top:.3rem">Nové měření · New reading</h2>
      </div>
    </div>
    <div class="panel-body">
      <div class="inline-form">
        <select
          class="select"
          aria-label="Measurement kind"
          value={newKind}
          onchange={(event) => chooseKind(event.currentTarget.value as BodyMeasurementKind)}
        >
          {#each BODY_METRIC_KEYS as kind (kind)}
            <option value={kind}>{isBodyMetricKey(kind) && kind !== 'blood_pressure' ? BODY_METRICS[kind].label : 'Blood pressure'}</option>
          {/each}
        </select>
        <input
          class="input value"
          type={isTextKind ? 'text' : 'number'}
          step="any"
          aria-label="Measurement value"
          placeholder={isTextKind ? '120/80' : 'e.g. 72.4'}
          bind:value={newValue}
          onkeydown={(event) => {
            if (event.key === 'Enter') void addMeasurement();
          }}
        />
      </div>
      <div class="inline-form">
        <input class="input unit" type="text" aria-label="Unit" placeholder="unit" bind:value={newUnit} />
        <input class="input date" type="date" aria-label="Recorded date" bind:value={newDate} />
      </div>
      <div class="inline-form">
        <input
          class="input"
          type="text"
          aria-label="Note"
          placeholder="Poznámka · Note…"
          bind:value={newNote}
          onkeydown={(event) => {
            if (event.key === 'Enter') void addMeasurement();
          }}
        />
        <button class="btn btn-primary btn-sm" type="button" disabled={busy || !newValue.trim()} onclick={addMeasurement}>
          <Icon name="plus" size={14} />
          Add
        </button>
      </div>
      <p class="hint">Text value is used for blood pressure; other kinds store a number.</p>
    </div>
  </section>

  <section class="panel" aria-label="Measurement filters">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Filtry · Filters</div>
        <h2 style="margin-top:.3rem">History</h2>
      </div>
      <span class="badge">{measurements.length}</span>
    </div>
    <div class="panel-body">
      <div class="inline-form">
        <select class="select" aria-label="Kind filter" bind:value={kindFilter}>
          <option value="">Všechny druhy · All kinds</option>
          {#each BODY_METRIC_KEYS as kind (kind)}
            <option value={kind}>{kind}</option>
          {/each}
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
      <p class="hint">Device entries arrive from Fitbit; journal frontmatter upserts by day.</p>
    </div>
  </section>
</div>

<section class="panel" aria-label="Measurement history">
  <div class="panel-header">
    <div>
      <div class="eyebrow">Historie · History</div>
      <h2 style="margin-top:.3rem">Záznamy · {measurements.length}</h2>
    </div>
  </div>
  <div class="panel-body tight">
    {#if loading}
      <div class="skeleton" style="height:14rem"></div>
    {:else if measurements.length === 0}
      <p class="muted" style="padding:1rem 0">No measurements in this range.</p>
    {:else}
      <div class="table-wrap">
        <table class="table">
          <thead>
            <tr><th>Date</th><th>Kind</th><th class="num">Value</th><th>Unit</th><th>Note</th><th>Source</th></tr>
          </thead>
          <tbody>
            {#each measurements as row (row.id)}
              <tr>
                <td class="mono">{formatDate(row.recorded_date || row.recorded_at)}</td>
                <td><span class="badge">{row.kind}</span></td>
                <td class="num mono">{formatMeasurementValue(row)}</td>
                <td class="muted">{row.unit ?? '—'}</td>
                <td class="muted">{row.note ?? '—'}</td>
                <td class="muted">{row.source}</td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
    {/if}
  </div>
</section>

<style>
  .measurement-grid {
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

  .inline-form .input:first-child,
  .inline-form .select:first-child {
    flex: 1;
    min-width: 0;
  }

  .inline-form .value {
    width: 8rem;
  }

  .inline-form .unit {
    width: 6rem;
  }

  .inline-form .date {
    width: 11rem;
  }

  .inline-form .compact {
    width: 5rem;
  }

  .hint {
    color: rgb(var(--muted));
    font-size: 0.66rem;
  }

  @media (max-width: 1000px) {
    .measurement-grid {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
