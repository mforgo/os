<script lang="ts">
  import type { Snippet } from 'svelte';

  let {
    eyebrow,
    title,
    lede = '',
    actions,
    children,
  }: {
    eyebrow: string;
    title: string;
    lede?: string;
    actions?: Snippet;
    children?: Snippet;
  } = $props();

  const actionContent = $derived(actions ?? children);
</script>

<header class="page-header">
  <div>
    <div class="eyebrow">{eyebrow}</div>
    <h1>{title}</h1>
    {#if lede}<p class="lede">{lede}</p>{/if}
  </div>
  {#if actionContent}
    <div class="page-actions">
      {@render actionContent()}
    </div>
  {/if}
</header>
