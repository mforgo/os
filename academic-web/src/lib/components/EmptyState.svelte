<script lang="ts">
  import type { ComponentProps, Snippet } from 'svelte';
  import Icon from './Icon.svelte';

  let {
    title,
    description = '',
    icon = 'spark',
    action,
    children,
  }: {
    title: string;
    description?: string;
    icon?: ComponentProps<typeof Icon>['name'];
    action?: Snippet;
    children?: Snippet;
  } = $props();

  const actionContent = $derived(action ?? children);
</script>

<div class="empty-state">
  <span class="empty-icon"><Icon name={icon} size={23} /></span>
  <h3>{title}</h3>
  {#if description}<p>{description}</p>{/if}
  {#if actionContent}{@render actionContent()}{/if}
</div>
