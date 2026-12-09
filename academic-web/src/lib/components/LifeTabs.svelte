<script lang="ts">
  import type { ComponentProps } from 'svelte';
  import Icon from './Icon.svelte';
  import { router } from '../router.svelte';

  const tabs: { path: string; label: string; icon: ComponentProps<typeof Icon>['name'] }[] = [
    { path: '/life', label: 'Přehled · Overview', icon: 'layers' },
    { path: '/life/contacts', label: 'Kontakty · Contacts', icon: 'history' },
    { path: '/life/documents', label: 'Doklady · Documents', icon: 'file' },
    { path: '/life/inventory', label: 'Majetek · Inventory', icon: 'archive' },
    { path: '/life/maintenance', label: 'Údržba · Maintenance', icon: 'clock' },
  ];
</script>

<nav class="tabs" aria-label="Life sections">
  {#each tabs as entry (entry.path)}
    <a class="tab" class:active={router.current.path === entry.path} href={`#${entry.path}`}>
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
