<script lang="ts">
  import type { ComponentProps, Snippet } from 'svelte';
  import { onMount } from 'svelte';
  import { api } from '../api';
  import { navGroups, type RouteName } from '../router.svelte';
  import Icon from './Icon.svelte';

  let { currentPath, children }: { currentPath: string; children: Snippet } = $props();

  /** Nav items mapped to togglable Life OS modules (design/10 §10.23). */
  const moduleForRoute: Partial<Record<RouteName, string>> = {
    plan: 'plan',
    time: 'time',
    money: 'money',
    body: 'body',
    mind: 'mind',
    life: 'life',
    study: 'study',
  };

  let enabled = $state<Record<string, boolean>>({});

  onMount(() => {
    void api
      .listModules()
      .then((response) => {
        enabled = Object.fromEntries(response.modules.map((module) => [module.name, module.enabled]));
      })
      .catch(() => {
        // Leave the nav intact when the platform API is unavailable: a failed
        // status fetch must never hide working domains.
      });
  });

  const visibleGroups = $derived(
    navGroups
      .map((group) => ({
        ...group,
        items: group.items.filter((item) => {
          const module = moduleForRoute[item.route];
          return !module || enabled[module] !== false;
        }),
      }))
      .filter((group) => group.items.length > 0),
  );
  const visibleNavItems = $derived(visibleGroups.map((group) => group.items[0]));

  function isActive(path: string): boolean {
    if (path === '/today') return currentPath === '/' || currentPath === '/today';
    return currentPath === path || currentPath.startsWith(`${path}/`);
  }
</script>

<div class="app-shell">
  <aside class="sidebar">
    <a class="brand" href="#/" aria-label="Academic OS home">
      <span class="brand-mark">A</span>
      <span>
        <span class="brand-name">Academic OS</span>
        <span class="brand-sub">Study workspace</span>
      </span>
    </a>

    <nav class="nav-scroll" aria-label="Primary">
      {#each visibleGroups as group}
        <div class="nav-group">
          <span class="nav-label">{group.label}</span>
          {#each group.items as item}
            <a class="nav-link" class:active={isActive(item.path)} href={`#${item.path}`}>
              <Icon name={item.icon as ComponentProps<typeof Icon>['name']} size={17} class="nav-icon" />
              <span>{item.label}</span>
            </a>
          {/each}
        </div>
      {/each}
    </nav>

    <div class="sidebar-footer">
      <div class="api-state">
        <span class="status-dot"></span>
        <span>Local API</span>
      </div>
      <div class="sidebar-user">
        <span class="user-badge">
          <span class="user-avatar">AO</span>
          <span>Private workspace</span>
        </span>
        <a class="icon-btn" style="color:#aab4ae" href="#/admin" aria-label="Open settings">
          <Icon name="settings" size={15} />
        </a>
      </div>
    </div>
  </aside>

  <div class="main-column">
    <header class="mobile-bar">
      <a class="brand" href="#/">
        <span class="brand-mark">A</span>
        <span>
          <span class="brand-name">Academic OS</span>
          <span class="brand-sub">Study workspace</span>
        </span>
      </a>
      <a class="icon-btn" style="color:#f4f0e8" href="#/admin" aria-label="Open settings">
        <Icon name="settings" size={18} />
      </a>
    </header>
    <nav class="mobile-nav" aria-label="Primary mobile">
      {#each visibleNavItems as item (item.path)}
        <a class:active={isActive(item.path)} href={`#${item.path}`}>{item.label}</a>
      {/each}
    </nav>
    <main>
      <div class="page">
        {@render children()}
      </div>
    </main>
  </div>
</div>

<style>
  /* Nine Life OS nav groups need more vertical room than the old two-group
     sidebar: keep the brand and footer pinned and scroll the links only. */
  .nav-scroll {
    display: flex;
    flex: 1;
    flex-direction: column;
    gap: 0.35rem;
    min-height: 0;
    overflow-y: auto;
    scrollbar-width: thin;
  }

  .nav-group:first-child .nav-label {
    margin-top: 0.2rem;
  }
</style>
