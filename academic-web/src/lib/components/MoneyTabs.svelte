<script lang="ts">
  import type { ComponentProps } from 'svelte';
  import Icon from './Icon.svelte';
  import { router } from '../router.svelte';

  const tabs: { path: string; label: string; icon: ComponentProps<typeof Icon>['name'] }[] = [
    { path: '/money', label: 'Přehled · Overview', icon: 'calculator' },
    { path: '/money/transactions', label: 'Transakce', icon: 'history' },
    { path: '/money/budgets', label: 'Rozpočty · Budgets', icon: 'chart' },
    { path: '/money/subscriptions', label: 'Odběry · Recurring', icon: 'refresh' },
    { path: '/money/insights', label: 'Přehledy · Insights', icon: 'spark' },
  ];
</script>

<nav class="tabs" aria-label="Money sections">
  {#each tabs as entry (entry.path)}
    <a
      class="tab"
      class:active={router.current.path === entry.path}
      href={`#${entry.path}`}
    >
      <Icon name={entry.icon} size={14} />
      {entry.label}
    </a>
  {/each}
</nav>

<style>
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
    color: rgb(var(--ink));
    background: rgb(var(--surface));
  }

  .tab.active {
    color: rgb(var(--ink));
    background: rgb(var(--surface));
    box-shadow: var(--shadow-sm);
  }
</style>
