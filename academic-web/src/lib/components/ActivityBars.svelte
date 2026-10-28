<script lang="ts">
  import type { DailyActivity } from '../analytics';
  import { formatDate } from '../format';

  let {
    data,
    limit = 30,
    label = 'reviews',
  }: { data: DailyActivity[]; limit?: number; label?: string } = $props();

  const visible = $derived(data.slice(-limit));
  const max = $derived(Math.max(1, ...visible.map((day) => day.reviews)));
</script>

<div>
  <div class="bar-chart" role="img" aria-label={`${label} per day`}>
    {#each visible as day (day.key)}
      <div class="bar-column">
        <span class="bar-tooltip">
          {formatDate(day.date)} · {day.reviews} {label}
          {#if day.retention !== null}· {(day.retention * 100).toFixed(0)}% retained{/if}
        </span>
        <div
          class="bar"
          class:hot={day.key === visible.at(-1)?.key && day.reviews > 0}
          style={`height:${Math.max(2, (day.reviews / max) * 100)}%`}
        ></div>
      </div>
    {/each}
  </div>
  <div class="chart-axis">
    <span>{visible.length ? formatDate(visible[0].date) : ''}</span>
    <span>Today</span>
  </div>
</div>

<style>
  .chart-axis {
    display: flex;
    justify-content: space-between;
    margin-top: 0.45rem;
    color: rgb(var(--muted));
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.54rem;
    letter-spacing: 0.05em;
    text-transform: uppercase;
  }
</style>
