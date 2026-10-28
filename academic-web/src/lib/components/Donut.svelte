<script lang="ts">
  import type { LifecycleBucket } from '../analytics';

  let {
    segments,
    size = 132,
    thickness = 13,
    centerValue,
    centerLabel = 'cards',
  }: {
    segments: LifecycleBucket[];
    size?: number;
    thickness?: number;
    centerValue?: number;
    centerLabel?: string;
  } = $props();

  const total = $derived(segments.reduce((sum, segment) => sum + segment.value, 0));
  const radius = $derived((size - thickness) / 2);
  const circumference = $derived(2 * Math.PI * radius);
  const colors: Record<string, string> = {
    new: '#be5b36',
    review: '#516c58',
    relearning: '#b0792d',
    learning: '#8a958e',
  };

  let offset = 0;
  const arcs = $derived(
    segments.map((segment) => {
      const fraction = total > 0 ? segment.value / total : 0;
      const arc = {
        ...segment,
        dash: `${fraction * circumference} ${circumference}`,
        offset: -offset,
      };
      offset += fraction * circumference;
      return arc;
    }),
  );
</script>

<div class="donut-wrap">
  <svg class="donut" width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden="true">
    <circle
      cx={size / 2}
      cy={size / 2}
      r={radius}
      fill="none"
      stroke="rgb(222 215 202 / .42)"
      stroke-width={thickness}
    />
    {#each arcs as arc}
      {#if arc.value > 0}
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={colors[arc.tone]}
          stroke-width={thickness}
          stroke-dasharray={arc.dash}
          stroke-dashoffset={arc.offset}
          stroke-linecap="butt"
        />
      {/if}
    {/each}
  </svg>
  <div class="donut-center">
    <strong>{centerValue ?? total}</strong>
    <span>{centerLabel}</span>
  </div>
</div>

<div class="legend">
  {#each segments as segment}
    <div class="legend-row">
      <span class="row" style="gap:.45rem">
        <span class="legend-dot" style={`background:${colors[segment.tone]}`}></span>
        <span>{segment.label}</span>
      </span>
      <span class="mono muted">{segment.value}</span>
    </div>
  {/each}
</div>

<style>
  .donut-wrap {
    position: relative;
    display: grid;
    flex: 0 0 auto;
    place-items: center;
    width: fit-content;
    margin: 0 auto;
  }

  .donut-center {
    position: absolute;
    display: flex;
    flex-direction: column;
    align-items: center;
    line-height: 1.1;
  }

  .donut-center strong {
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1.65rem;
    font-weight: 520;
    letter-spacing: -0.02em;
  }

  .donut-center span {
    margin-top: 0.15rem;
    color: rgb(var(--muted));
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.51rem;
    letter-spacing: 0.07em;
    text-transform: uppercase;
  }

  .legend {
    display: flex;
    flex-direction: column;
    gap: 0.55rem;
    width: 100%;
    margin-top: 1rem;
  }
</style>
