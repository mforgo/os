<script lang="ts">
  import type { Snippet } from 'svelte';
  import Icon from './Icon.svelte';

  let {
    label,
    value,
    detail = '',
    icon,
    tone = 'ink',
    footer,
  }: {
    label: string;
    value: string | number;
    detail?: string;
    icon: 'layers' | 'chart' | 'flame' | 'clock' | 'cards' | 'book' | 'archive' | 'database' | 'award' | 'calculator';
    tone?: 'ink' | 'accent' | 'sage' | 'amber';
    footer?: Snippet;
  } = $props();
</script>

<article class="stat-card tone-{tone}">
  <div class="stat-top">
    <span class="stat-label">{label}</span>
    <span class="stat-icon"><Icon name={icon} size={16} /></span>
  </div>
  <div class="stat-value">{value}</div>
  {#if detail}<p class="stat-detail">{detail}</p>{/if}
  {#if footer}<div class="stat-footer">{@render footer()}</div>{/if}
</article>

<style>
  .stat-card {
    position: relative;
    padding: 1.15rem 1.2rem 1.05rem;
    overflow: hidden;
    border: 1px solid rgb(var(--line) / 0.86);
    border-radius: 1rem;
    background: rgb(var(--surface) / 0.9);
    box-shadow: var(--shadow-sm);
  }

  .stat-card::after {
    position: absolute;
    top: -2.4rem;
    right: -2.4rem;
    width: 6rem;
    height: 6rem;
    border-radius: 50%;
    content: '';
    background: rgb(var(--line) / 0.22);
  }

  .tone-accent::after {
    background: rgb(var(--accent) / 0.1);
  }

  .tone-sage::after {
    background: rgb(var(--sage) / 0.1);
  }

  .tone-amber::after {
    background: rgb(var(--amber) / 0.11);
  }

  .stat-top {
    position: relative;
    z-index: 1;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem;
  }

  .stat-label {
    color: rgb(var(--muted));
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.6rem;
    letter-spacing: 0.09em;
    text-transform: uppercase;
  }

  .stat-icon {
    display: grid;
    place-items: center;
    width: 1.75rem;
    height: 1.75rem;
    border: 1px solid rgb(var(--line) / 0.8);
    border-radius: 50%;
    color: rgb(var(--muted));
    background: rgb(var(--surface));
  }

  .tone-accent .stat-icon {
    color: rgb(var(--accent));
    background: rgb(var(--accent-soft));
  }

  .tone-sage .stat-icon {
    color: rgb(var(--sage));
    background: rgb(var(--sage) / 0.09);
  }

  .tone-amber .stat-icon {
    color: rgb(var(--amber));
    background: rgb(var(--amber) / 0.09);
  }

  .stat-value {
    position: relative;
    z-index: 1;
    margin-top: 0.65rem;
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 2.15rem;
    font-variant-numeric: tabular-nums;
    letter-spacing: -0.03em;
    line-height: 1;
  }

  .stat-detail {
    position: relative;
    z-index: 1;
    margin-top: 0.36rem;
    color: rgb(var(--muted));
    font-size: 0.7rem;
  }

  .stat-footer {
    position: relative;
    z-index: 1;
    margin-top: 0.7rem;
  }
</style>
