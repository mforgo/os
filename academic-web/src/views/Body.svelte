<script lang="ts">
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import BodyTabs from '../lib/components/BodyTabs.svelte';
  import { api, errorMessage } from '../lib/api';
  import { formatDate, toDayKey } from '../lib/format';
  import {
    formatMetricValue,
    formatMeasurementValue,
    formatWorkoutDistance,
    formatWorkoutDuration,
    trendArrow,
    trendTone,
  } from '../lib/body';
  import type { BodyMeasurement, BodySummary, BodySummaryPeriod } from '../lib/types';

  const periods: { value: BodySummaryPeriod; label: string }[] = [
    { value: 'day', label: 'Den · Day' },
    { value: 'week', label: 'Týden · Week' },
    { value: 'month', label: 'Měsíc · Month' },
  ];
  const today = toDayKey(new Date());

  let period = $state<BodySummaryPeriod>('week');
  let date = $state(today);
  let summary = $state<BodySummary | null>(null);
  let recent = $state<BodyMeasurement[]>([]);
  let loading = $state(true);
  let error = $state('');
  let reloadToken = $state(0);

  const weight = $derived(summary?.measurements?.weight_kg);
  const sleep = $derived(summary?.measurements?.sleep_hours);
  const mood = $derived(summary?.measurements?.mood);
  const energy = $derived(summary?.measurements?.energy);
  const steps = $derived(summary?.measurements?.steps);
  const restingHr = $derived(summary?.measurements?.resting_hr);
  const hrv = $derived(summary?.measurements?.hrv);
  const workouts = $derived(summary?.workouts);
  const nutrition = $derived(summary?.nutrition);
  const maxKindCount = $derived(Math.max(1, ...(workouts?.by_kind ?? []).map((row) => row.count)));
  const maxMacro = $derived(
    Math.max(1, nutrition?.protein_g ?? 0, nutrition?.carbs_g ?? 0, nutrition?.fat_g ?? 0),
  );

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
      loadPart(() => api.getBodySummary(period, date), (value) => (summary = value)),
      loadPart(
        () => api.listBodyMeasurements({ limit: 8 }),
        (value) =>
          (recent = [...(value.measurements ?? [])]
            .sort((a, b) => b.recorded_at.localeCompare(a.recorded_at))
            .slice(0, 8)),
      ),
    ]);
    loading = false;
  }

  $effect(() => {
    void reloadToken;
    void period;
    void date;
    void load();
  });
</script>

<PageHeader
  eyebrow="Tělo · Body"
  title="Tělo."
  lede="Latest metrics, training load and nutrition in one place. Device data enriches; manual entry always works."
>
  <button class="btn btn-secondary" type="button" onclick={() => (reloadToken += 1)} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <a class="btn btn-primary" href="#/body/measurements">
    <Icon name="plus" size={15} />
    Zapsat měření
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

<section class="panel" aria-label="Summary period">
  <div class="panel-body filters">
    <span class="eyebrow">Období · Period</span>
    <select class="select" aria-label="Summary period" bind:value={period}>
      {#each periods as option (option.value)}
        <option value={option.value}>{option.label}</option>
      {/each}
    </select>
    <input class="input date" type="date" aria-label="Summary date" bind:value={date} />
    <span class="hint">Latest value and average for {summary?.from ?? '—'} → {summary?.to ?? '—'}</span>
  </div>
</section>

<section class="grid grid-4 stats" aria-label="Body at a glance">
  <div class="panel stat">
    <div class="eyebrow">Váha · Weight</div>
    <strong>{formatMetricValue('weight_kg', weight?.latest, weight?.unit)}</strong>
    <span class="muted">
      avg {formatMetricValue('weight_kg', weight?.avg, weight?.unit)}
      <span class="trend tone-{trendTone('weight_kg', weight?.latest, weight?.avg)}">
        {trendArrow(weight?.latest, weight?.avg)}
      </span>
    </span>
  </div>
  <div class="panel stat">
    <div class="eyebrow">Spánek · Sleep</div>
    <strong>{formatMetricValue('sleep_hours', sleep?.latest, sleep?.unit)}</strong>
    <span class="muted">
      avg {formatMetricValue('sleep_hours', sleep?.avg, sleep?.unit)}
      <span class="trend tone-{trendTone('sleep_hours', sleep?.latest, sleep?.avg)}">
        {trendArrow(sleep?.latest, sleep?.avg)}
      </span>
    </span>
  </div>
  <div class="panel stat">
    <div class="eyebrow">Nálada & energie · Mood / energy</div>
    <strong>
      {formatMetricValue('mood', mood?.latest, mood?.unit)} · {formatMetricValue('energy', energy?.latest, energy?.unit)}
    </strong>
    <span class="muted">
      avg {formatMetricValue('mood', mood?.avg, mood?.unit)} / {formatMetricValue('energy', energy?.avg, energy?.unit)}
    </span>
  </div>
  <div class="panel stat">
    <div class="eyebrow">Kroky · Steps</div>
    <strong>{formatMetricValue('steps', steps?.latest, steps?.unit)}</strong>
    <span class="muted">
      avg {formatMetricValue('steps', steps?.avg, steps?.unit)}
      <span class="trend tone-{trendTone('steps', steps?.latest, steps?.avg)}">
        {trendArrow(steps?.latest, steps?.avg)}
      </span>
    </span>
  </div>
</section>

<div class="body-grid">
  <section class="panel" aria-label="Resting heart rate and HRV">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Klídkové hodnoty · Vitals</div>
        <h2 style="margin-top:.3rem">Resting HR & HRV</h2>
      </div>
      <Icon name="flame" size={16} />
    </div>
    <div class="panel-body tight">
      <div class="vital-row">
        <div class="vital-copy">
          <strong>Resting HR</strong>
          <span class="muted">avg {formatMetricValue('resting_hr', restingHr?.avg, restingHr?.unit)}</span>
        </div>
        <span class="mono vital-value">{formatMetricValue('resting_hr', restingHr?.latest, restingHr?.unit)}</span>
        <span class="trend tone-{trendTone('resting_hr', restingHr?.latest, restingHr?.avg)}">
          {trendArrow(restingHr?.latest, restingHr?.avg)}
        </span>
      </div>
      <div class="vital-row">
        <div class="vital-copy">
          <strong>HRV</strong>
          <span class="muted">avg {formatMetricValue('hrv', hrv?.avg, hrv?.unit)}</span>
        </div>
        <span class="mono vital-value">{formatMetricValue('hrv', hrv?.latest, hrv?.unit)}</span>
        <span class="trend tone-{trendTone('hrv', hrv?.latest, hrv?.avg)}">
          {trendArrow(hrv?.latest, hrv?.avg)}
        </span>
      </div>
      <p class="hint">Arrow compares the latest reading with this period's average.</p>
    </div>
  </section>

  <section class="panel" aria-label="Workout summary">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Tréninky · Workouts</div>
        <h2 style="margin-top:.3rem">{workouts?.count ?? 0} sessions</h2>
      </div>
      <a class="btn btn-sm btn-ghost" href="#/body/workouts">Detail →</a>
    </div>
    <div class="panel-body tight">
      <div class="summary-facts">
        <span><span class="muted">Duration</span> {formatWorkoutDuration(workouts?.duration_min)}</span>
        <span><span class="muted">Distance</span> {formatWorkoutDistance(workouts?.distance_m)}</span>
        <span><span class="muted">Load</span> {workouts?.training_load ?? 0}</span>
      </div>
      {#if (workouts?.by_kind ?? []).length === 0}
        <p class="muted" style="padding:.8rem 0">No workouts in this period.</p>
      {:else}
        <div class="kind-rows">
          {#each workouts?.by_kind ?? [] as row (row.kind)}
            <div class="kind-row">
              <div class="kind-head">
                <strong>{row.kind}</strong>
                <span class="mono">{row.count}× · {formatWorkoutDuration(row.duration_min ?? 0)}</span>
              </div>
              <div class="bar-track" aria-hidden="true">
                <div class="bar-fill" style:width={`${Math.round((row.count / maxKindCount) * 100)}%`}></div>
              </div>
            </div>
          {/each}
        </div>
      {/if}
    </div>
  </section>

  <section class="panel" aria-label="Nutrition summary">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Výživa · Nutrition</div>
        <h2 style="margin-top:.3rem">{Math.round(nutrition?.kcal ?? 0)} kcal</h2>
      </div>
      <a class="btn btn-sm btn-ghost" href="#/body/nutrition">Detail →</a>
    </div>
    <div class="panel-body tight">
      <div class="macro-rows">
        <div class="macro-row">
          <span>Protein</span>
          <div class="bar-track" aria-hidden="true"><div class="bar-fill" style:width={`${Math.round(((nutrition?.protein_g ?? 0) / maxMacro) * 100)}%`}></div></div>
          <span class="mono">{Math.round(nutrition?.protein_g ?? 0)} g</span>
        </div>
        <div class="macro-row">
          <span>Carbs</span>
          <div class="bar-track" aria-hidden="true"><div class="bar-fill" style:width={`${Math.round(((nutrition?.carbs_g ?? 0) / maxMacro) * 100)}%`}></div></div>
          <span class="mono">{Math.round(nutrition?.carbs_g ?? 0)} g</span>
        </div>
        <div class="macro-row">
          <span>Fat</span>
          <div class="bar-track" aria-hidden="true"><div class="bar-fill" style:width={`${Math.round(((nutrition?.fat_g ?? 0) / maxMacro) * 100)}%`}></div></div>
          <span class="mono">{Math.round(nutrition?.fat_g ?? 0)} g</span>
        </div>
      </div>
      <p class="hint">{nutrition?.entries ?? 0} entries in this period.</p>
    </div>
  </section>
</div>

<section class="panel" aria-label="Recent measurements">
  <div class="panel-header">
    <div>
      <div class="eyebrow">Poslední měření · Recent</div>
      <h2 style="margin-top:.3rem">Measurements</h2>
    </div>
    <a class="btn btn-sm btn-ghost" href="#/body/measurements">Vše · All →</a>
  </div>
  <div class="panel-body tight">
    {#if loading}
      <div class="skeleton" style="height:10rem"></div>
    {:else if recent.length === 0}
      <p class="muted" style="padding:1rem 0">No measurements yet. Start with weight or sleep.</p>
    {:else}
      <div class="table-wrap">
        <table class="table">
          <thead>
            <tr><th>Date</th><th>Kind</th><th class="num">Value</th><th>Unit</th><th>Note</th><th>Source</th></tr>
          </thead>
          <tbody>
            {#each recent as row (row.id)}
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
  .filters {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.65rem;
    padding: 0.9rem 1.15rem;
  }

  .filters .date {
    width: 11rem;
  }

  .filters .hint {
    margin-left: auto;
  }

  .stats {
    margin: 1rem 0;
  }

  .stat {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    padding: 1rem 1.1rem;
  }

  .stat strong {
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1.6rem;
    font-weight: 500;
    line-height: 1.15;
  }

  .stat .muted {
    font-size: 0.66rem;
  }

  .trend {
    padding: 0 0.25rem;
    font-size: 0.85rem;
  }

  .tone-good {
    color: rgb(var(--sage));
  }

  .tone-bad {
    color: rgb(var(--rose));
  }

  .tone-flat,
  .tone-none {
    color: rgb(var(--muted));
  }

  .body-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 1rem;
    align-items: start;
    margin-bottom: 1rem;
  }

  .vital-row {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    padding: 0.55rem 0.1rem;
    border-bottom: 1px solid rgb(var(--line) / 0.55);
  }

  .vital-copy {
    display: flex;
    flex: 1;
    flex-direction: column;
    min-width: 0;
    line-height: 1.3;
  }

  .vital-copy strong {
    font-size: 0.78rem;
  }

  .vital-copy .muted {
    font-size: 0.62rem;
  }

  .vital-value {
    font-size: 0.95rem;
    white-space: nowrap;
  }

  .summary-facts {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem 1rem;
    padding: 0.25rem 0 0.75rem;
    font-size: 0.75rem;
  }

  .summary-facts .muted {
    font-size: 0.65rem;
  }

  .kind-rows,
  .macro-rows {
    display: flex;
    flex-direction: column;
    gap: 0.7rem;
  }

  .kind-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.6rem;
    font-size: 0.72rem;
  }

  .kind-head .mono {
    color: rgb(var(--muted));
    font-size: 0.66rem;
  }

  .bar-track {
    height: 0.4rem;
    margin-top: 0.35rem;
    overflow: hidden;
    border-radius: 99px;
    background: rgb(var(--line) / 0.5);
  }

  .bar-fill {
    height: 100%;
    min-width: 2px;
    border-radius: inherit;
    background: rgb(var(--accent) / 0.6);
  }

  .macro-row {
    display: grid;
    grid-template-columns: 4.4rem minmax(0, 1fr) 3.6rem;
    align-items: center;
    gap: 0.6rem;
    font-size: 0.72rem;
  }

  .macro-row .bar-track {
    margin-top: 0;
  }

  .macro-row .mono {
    color: rgb(var(--muted));
    font-size: 0.68rem;
    text-align: right;
  }

  @media (max-width: 1100px) {
    .body-grid {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
