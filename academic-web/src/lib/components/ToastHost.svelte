<script lang="ts">
  import { toasts } from '../stores/toasts.svelte';
  import Icon from './Icon.svelte';
</script>

<div class="toast-region" aria-live="polite" aria-atomic="false">
  {#each toasts.items as toast (toast.id)}
    <div class="toast {toast.tone}" role="status">
      <Icon
        name={toast.tone === 'error' ? 'alert' : toast.tone === 'success' ? 'check' : 'spark'}
        size={16}
      />
      <span>{toast.message}</span>
      <button
        class="icon-btn"
        style="margin-left:auto;width:1.5rem;height:1.5rem"
        type="button"
        onclick={() => toasts.dismiss(toast.id)}
        aria-label="Dismiss notification"
      >
        <Icon name="x" size={13} />
      </button>
    </div>
  {/each}
</div>
