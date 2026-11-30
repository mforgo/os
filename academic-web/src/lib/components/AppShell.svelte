<script lang="ts">
  import type { ComponentProps, Snippet } from 'svelte';
  import { navItems } from '../router.svelte';
  import Icon from './Icon.svelte';

  let { currentPath, children }: { currentPath: string; children: Snippet } = $props();

  const workspaceItems = $derived(navItems.filter((item) => item.group === 'workspace'));
  const manageItems = $derived(navItems.filter((item) => item.group === 'manage'));

  function isActive(path: string): boolean {
    if (path === '/') return currentPath === '/' || currentPath === '/dashboard';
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

    <nav class="sidebar-nav" aria-label="Primary">
      <div class="nav-group">
        <span class="nav-label">Workspace</span>
        {#each workspaceItems as item}
          <a class="nav-link" class:active={isActive(item.path)} href={`#${item.path}`}>
            <Icon name={item.icon as ComponentProps<typeof Icon>['name']} size={17} class="nav-icon" />
            <span>{item.label}</span>
          </a>
        {/each}
      </div>
      <div class="nav-group">
        <span class="nav-label">Manage</span>
        {#each manageItems as item}
          <a class="nav-link" class:active={isActive(item.path)} href={`#${item.path}`}>
            <Icon name={item.icon as ComponentProps<typeof Icon>['name']} size={17} class="nav-icon" />
            <span>{item.label}</span>
          </a>
        {/each}
      </div>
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
      {#each navItems as item}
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
