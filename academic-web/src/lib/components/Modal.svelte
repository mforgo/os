<script lang="ts">
  import type { Snippet } from 'svelte';
  import Icon from './Icon.svelte';

  let {
    open,
    title,
    subtitle = '',
    wide = false,
    onclose,
    children,
    footer,
  }: {
    open: boolean;
    title: string;
    subtitle?: string;
    wide?: boolean;
    onclose: () => void;
    children: Snippet;
    footer?: Snippet;
  } = $props();

  function onkeydown(event: KeyboardEvent): void {
    if (open && event.key === 'Escape') onclose();
  }
</script>

<svelte:window onkeydown={onkeydown} />

{#if open}
  <div
    class="modal-backdrop"
    role="presentation"
    onclick={(event) => {
      if (event.target === event.currentTarget) onclose();
    }}
  >
    <div class="modal" class:wide role="dialog" aria-modal="true" aria-label={title}>
      <div class="modal-header">
        <div>
          <h2>{title}</h2>
          {#if subtitle}<p class="hint" style="margin-top:.3rem">{subtitle}</p>{/if}
        </div>
        <button class="icon-btn" type="button" onclick={onclose} aria-label="Close dialog">
          <Icon name="x" size={17} />
        </button>
      </div>
      <div class="modal-body">
        {@render children()}
      </div>
      {#if footer}
        <div class="modal-footer">
          {@render footer()}
        </div>
      {/if}
    </div>
  </div>
{/if}
