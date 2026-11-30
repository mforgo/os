<script lang="ts">
  type Axis = {
    label: string;
    value: number;
    description?: string;
  };

  let {
    axes,
    size = 320,
    levels = 5,
    max = 5,
    color = 'rgb(var(--accent))',
    fill = 'rgb(var(--accent) / 0.18)',
    labelColor = 'rgb(var(--ink))',
    gridColor = 'rgb(var(--line))',
  }: {
    axes: Axis[];
    size?: number;
    levels?: number;
    max?: number;
    color?: string;
    fill?: string;
    labelColor?: string;
    gridColor?: string;
  } = $props();

  const padding = $derived(Math.max(44, size * 0.16));
  const radius = $derived((size - padding * 2) / 2);
  const center = $derived(size / 2);
  const angleStep = $derived((Math.PI * 2) / Math.max(axes.length, 1));

  function pointAt(index: number, value: number): { x: number; y: number } {
    const angle = -Math.PI / 2 + index * angleStep;
    const r = radius * (Math.max(0, Math.min(value, max)) / max);
    return {
      x: center + Math.cos(angle) * r,
      y: center + Math.sin(angle) * r,
    };
  }

  function polygon(values: number[]): string {
    return values
      .map((value, index) => {
        const p = pointAt(index, value);
        return `${p.x},${p.y}`;
      })
      .join(' ');
  }

  const rings = $derived(Array.from({ length: levels }, (_, i) => ((i + 1) / levels) * max));
  const dataPolygon = $derived(polygon(axes.map((axis) => axis.value)));
  const outerPolygon = $derived(polygon(axes.map(() => max)));

  function labelPoint(index: number) {
    const angle = -Math.PI / 2 + index * angleStep;
    const r = radius + 28;
    const x = center + Math.cos(angle) * r;
    const y = center + Math.sin(angle) * r;
    const cos = Math.cos(angle);
    const anchor = Math.abs(cos) < 0.2 ? 'middle' : cos > 0 ? 'start' : 'end';
    const dy = Math.sin(angle) > 0.35 ? '0.9em' : Math.sin(angle) < -0.35 ? '-0.2em' : '0.32em';
    return { x, y, anchor, dy };
  }
</script>

<div class="radar-chart" style={`max-width:${size}px`}>
  <svg
    viewBox={`0 0 ${size} ${size}`}
    width={size}
    height={size}
    role="img"
    aria-label="Radar chart showing profile values across axes"
  >
    <defs>
      <filter id="radar-glow" x="-20%" y="-20%" width="140%" height="140%">
        <feGaussianBlur stdDeviation="2.5" result="blur" />
        <feMerge>
          <feMergeNode in="blur" />
          <feMergeNode in="SourceGraphic" />
        </feMerge>
      </filter>
    </defs>

    <!-- grid rings -->
    {#each rings as ring}
      <polygon
        points={polygon(axes.map(() => ring))}
        fill="none"
        stroke={gridColor}
        stroke-width={ring === max ? 1.2 : 0.8}
        opacity={ring === max ? 0.9 : 0.55}
      />
    {/each}

    <!-- axes -->
    {#each axes as _, index}
      {@const outer = pointAt(index, max)}
      <line
        x1={center}
        y1={center}
        x2={outer.x}
        y2={outer.y}
        stroke={gridColor}
        stroke-width="0.8"
        opacity="0.7"
      />
    {/each}

    <!-- data -->
    <polygon
      points={dataPolygon}
      fill={fill}
      stroke={color}
      stroke-width="2.4"
      stroke-linejoin="round"
      filter="url(#radar-glow)"
    />

    <!-- data points -->
    {#each axes as axis, index}
      {@const p = pointAt(index, axis.value)}
      <circle cx={p.x} cy={p.y} r="4" fill={color} stroke="rgb(var(--surface))" stroke-width="2" />
    {/each}

    <!-- labels -->
    {#each axes as axis, index}
      {@const lp = labelPoint(index)}
      <text
        x={lp.x}
        y={lp.y}
        text-anchor={lp.anchor}
        dy={lp.dy}
        fill={labelColor}
        font-size="11"
        font-family="'IBM Plex Mono', monospace"
      >
        {axis.label}
      </text>
      <text
        x={lp.x}
        y={lp.y}
        text-anchor={lp.anchor}
        dy={lp.dy === '0.9em' ? '2.1em' : lp.dy === '-0.2em' ? '-1.35em' : '1.55em'}
        fill="rgb(var(--muted))"
        font-size="10"
        font-family="'IBM Plex Mono', monospace"
      >
        {axis.value}/{max}
      </text>
    {/each}
  </svg>
</div>

<style>
  .radar-chart {
    width: 100%;
    margin: 0 auto;
  }

  svg {
    display: block;
    width: 100%;
    height: auto;
    overflow: visible;
  }
</style>
