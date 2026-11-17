<script lang="ts">
  import type { ComponentProps } from 'svelte';
  import EmptyState from '../lib/components/EmptyState.svelte';
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import { router } from '../lib/router.svelte';

  let {
    eyebrow,
    title,
    description,
    phase,
    icon = 'spark',
    highlights = [],
  }: {
    eyebrow: string;
    title: string;
    description: string;
    phase: string;
    icon?: ComponentProps<typeof Icon>['name'];
    highlights?: string[];
  } = $props();
</script>

<PageHeader {eyebrow} {title} lede={description} />

<div class="placeholder-grid">
  <section class="panel">
    <EmptyState
      title={`${title} arrives in ${phase}.`}
      description="The data foundation is already in place. The interface for this domain ships in the next build phase — nothing you capture here will be lost."
      {icon}
    >
      <button class="btn btn-secondary" type="button" onclick={() => router.navigate('/today')}>
        <Icon name="home" size={15} />
        Back to Today
      </button>
    </EmptyState>
  </section>

  <section class="panel coming">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Planned in {phase}</div>
        <h2 style="margin-top:.3rem">What is coming</h2>
      </div>
    </div>
    <div class="panel-body tight">
      {#if highlights.length === 0}
        <p class="muted" style="padding:.8rem 0">Details are being finalised.</p>
      {:else}
        {#each highlights as highlight (highlight)}
          <div class="highlight-row">
            <Icon name="check" size={14} />
            <span>{highlight}</span>
          </div>
        {/each}
      {/if}
    </div>
  </section>
</div>

<style>
  .placeholder-grid {
    display: grid;
    grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr);
    gap: 1rem;
    align-items: start;
  }

  .coming {
    position: sticky;
    top: 1rem;
  }

  .highlight-row {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    padding: 0.6rem 0.1rem;
    border-bottom: 1px solid rgb(var(--line) / 0.55);
    font-size: 0.76rem;
  }

  .highlight-row:last-child {
    border-bottom: 0;
  }

  .highlight-row :global(svg) {
    color: rgb(var(--sage));
  }

  @media (max-width: 940px) {
    .placeholder-grid {
      grid-template-columns: minmax(0, 1fr);
    }

    .coming {
      position: static;
    }
  }
</style>
