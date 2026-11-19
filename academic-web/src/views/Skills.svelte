<script lang="ts">
  import { onMount } from 'svelte';
  import EmptyState from '../lib/components/EmptyState.svelte';
  import Icon from '../lib/components/Icon.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import StatCard from '../lib/components/StatCard.svelte';
  import { api, errorMessage } from '../lib/api';
  import { formatDate, plural, truncate } from '../lib/format';
  import { router } from '../lib/router.svelte';
  import type { SkillNode, SkillNodeStatus, SkillTree } from '../lib/types';

  type StatusFilter = 'all' | SkillNodeStatus;

  let tree = $state<SkillTree | null>(null);
  let loading = $state(true);
  let error = $state('');
  let search = $state('');
  let branchFilter = $state('');
  let statusFilter = $state<StatusFilter>('all');
  let selectedId = $state<string | null>(null);

  const nodes = $derived(tree?.nodes ?? []);
  const branches = $derived(tree?.branches ?? []);
  const nodeById = $derived(new Map(nodes.map((node) => [node.id, node])));
  const filteredNodes = $derived.by(() => {
    const query = search.trim().toLowerCase();
    return nodes.filter((node) => {
      if (branchFilter && node.branch !== branchFilter) return false;
      if (statusFilter !== 'all' && node.status !== statusFilter) return false;
      if (!query) return true;
      return (
        node.name.toLowerCase().includes(query) ||
        node.id.toLowerCase().includes(query) ||
        node.tags.some((tag) => tag.toLowerCase().includes(query))
      );
    });
  });
  const selectedNode = $derived(
    (selectedId ? nodeById.get(selectedId) : undefined) ?? filteredNodes[0] ?? null,
  );
  const prerequisites = $derived(
    selectedNode ? selectedNode.prereq.map((id) => ({ id, node: nodeById.get(id) })) : [],
  );
  const unlocks = $derived(
    selectedNode ? selectedNode.unlock.map((id) => ({ id, node: nodeById.get(id) })) : [],
  );

  async function load(): Promise<void> {
    loading = true;
    error = '';
    try {
      tree = await api.getSkillTree();
    } catch (failure) {
      error = errorMessage(failure);
    } finally {
      loading = false;
    }
  }

  onMount(() => {
    selectedId = router.current.query.get('node');
    void load();
  });

  function resetFilters(): void {
    search = '';
    branchFilter = '';
    statusFilter = 'all';
  }

  function statusBadge(status: SkillNodeStatus): string {
    if (status === 'mastered') return 'badge-sage';
    if (status === 'available') return 'badge-accent';
    return 'badge-amber';
  }

  function checkpointBadge(status: string | null): string {
    if (status === 'passed') return 'badge-sage';
    if (status === 'failed') return 'badge-rose';
    return 'badge-amber';
  }

  function branchTitle(id: string): string {
    return branches.find((branch) => branch.id === id)?.title ?? id;
  }

  function gateText(node: SkillNode): string {
    if (node.kind === 'checkpoint') return node.gate.checkpoint || 'Checkpoint attempt';
    const parts: string[] = [];
    if (node.progress.required_solved !== null) {
      parts.push(`${node.progress.solved}/${node.progress.required_solved} problems`);
    }
    if (node.progress.required_stars !== null) {
      parts.push(`${node.progress.stars}/${node.progress.required_stars} stars`);
    }
    return parts.length ? parts.join(' · ') : 'No numeric gate';
  }

  function gateWidth(node: SkillNode): number {
    if (node.kind === 'checkpoint') return node.progress.met ? 100 : 0;
    const required = node.progress.required_solved;
    if (required && required > 0) return Math.min(100, (node.progress.solved / required) * 100);
    return 0;
  }
</script>

<PageHeader
  eyebrow="Skill tree"
  title="Skills."
  lede="Read-only progress through branches, prerequisites, gates, and problem sets. Nothing here grades work or changes the ledger."
>
  <button class="btn btn-secondary" type="button" onclick={load} disabled={loading}>
    <Icon name="refresh" size={15} />
    Refresh
  </button>
  <a class="btn btn-secondary" href="#/study">
    <Icon name="spark" size={15} />
    Today's plan
  </a>
  <a class="btn btn-primary" href="#/review">
    <Icon name="play" size={15} />
    Open Review
  </a>
</PageHeader>

{#if error}
  <div class="alert alert-error" role="alert" style="margin-bottom:1rem">
    <Icon name="alert" size={17} />
    <span>{error}</span>
    <button class="btn btn-sm btn-ghost" style="margin-left:auto" type="button" onclick={load}>
      Retry
    </button>
  </div>
{/if}

{#if loading && !tree}
  <div class="stack">
    <div class="grid grid-4">
      {#each [0, 1, 2, 3] as slot (slot)}
        <div class="skeleton" style="height:7.5rem"></div>
      {/each}
    </div>
    <div class="skeleton" style="height:10rem"></div>
    <div class="skeleton" style="height:24rem"></div>
  </div>
{:else if !tree}
  <div class="panel">
    <EmptyState
      title="The skill tree is not available yet."
      description="The tree is synced from local datasets. Try again when the API is ready; this view never modifies progress."
      icon="award"
    >
      <button class="btn btn-primary" type="button" onclick={load}>Try again</button>
    </EmptyState>
  </div>
{:else}
  <div class="grid grid-4 summary-stats" aria-label="Skill tree summary">
    <StatCard
      label="Nodes"
      value={tree.summary.nodes}
      detail={`${plural(tree.summary.branches, 'branch')} synced`}
      icon="book"
    />
    <StatCard
      label="Mastered"
      value={tree.summary.mastered}
      detail={`${tree.summary.available} available now`}
      icon="chart"
      tone="sage"
    />
    <StatCard
      label="Problems solved"
      value={tree.summary.solved_problems}
      detail={`${plural(tree.summary.edges, 'prerequisite link')}`}
      icon="cards"
      tone="accent"
    />
    <StatCard
      label="Checkpoints passed"
      value={tree.summary.checkpoints_passed}
      detail={`${tree.summary.locked} nodes still locked`}
      icon="archive"
      tone="amber"
    />
  </div>

  <section class="panel branch-panel">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Branches</div>
        <h2 style="margin-top:.3rem">Where the tree grows</h2>
      </div>
      <button class="btn btn-sm btn-ghost" type="button" onclick={resetFilters}>Clear selection</button>
    </div>
    <div class="panel-body branch-grid">
      {#each branches as branch (branch.id)}
        <button
          class="branch-card"
          class:active={branchFilter === branch.id}
          type="button"
          aria-pressed={branchFilter === branch.id}
          onclick={() => (branchFilter = branchFilter === branch.id ? '' : branch.id)}
        >
          <span class="row-between">
            <strong>{branch.title}</strong>
            <span class="badge">{plural(branch.node_count, 'node')}</span>
          </span>
          <span class="branch-description">{branch.description}</span>
          <span class="branch-counts">
            <span class="badge badge-sage">{branch.counts.mastered} mastered</span>
            <span class="badge badge-accent">{branch.counts.available} open</span>
            <span class="badge">{branch.counts.locked} locked</span>
          </span>
          <span class="progress-track">
            <span
              class="progress-fill"
              style={`width:${branch.node_count ? (branch.counts.mastered / branch.node_count) * 100 : 0}%`}
            ></span>
          </span>
        </button>
      {:else}
        <p class="muted empty-copy">No branches have been synced.</p>
      {/each}
    </div>
  </section>

  <section class="panel filter-panel" aria-label="Skill node filters">
    <div class="panel-header">
      <div>
        <div class="eyebrow">Find a node</div>
        <h2 style="margin-top:.3rem">Filters</h2>
      </div>
      <button class="btn btn-sm btn-ghost" type="button" onclick={resetFilters}>Reset</button>
    </div>
    <div class="panel-body filter-grid">
      <label class="field">
        <span class="label">Search</span>
        <input class="input" type="search" placeholder="Name, id, or tag" bind:value={search} />
      </label>
      <label class="field">
        <span class="label">Branch</span>
        <select class="select" bind:value={branchFilter}>
          <option value="">All branches</option>
          {#each branches as branch (branch.id)}
            <option value={branch.id}>{branch.title}</option>
          {/each}
        </select>
      </label>
      <label class="field">
        <span class="label">Status</span>
        <select class="select" bind:value={statusFilter}>
          <option value="all">All statuses</option>
          <option value="mastered">Mastered</option>
          <option value="available">Available</option>
          <option value="locked">Locked</option>
        </select>
      </label>
    </div>
  </section>

  <div class="tree-grid">
    <section class="panel node-panel">
      <div class="panel-header">
        <div>
          <div class="eyebrow">Tree</div>
          <h2 style="margin-top:.3rem">{filteredNodes.length} shown</h2>
        </div>
      </div>
      <div class="panel-body tight node-list">
        {#each filteredNodes as node (node.id)}
          <button
            class="node-row"
            class:selected={selectedNode?.id === node.id}
            type="button"
            aria-pressed={selectedNode?.id === node.id}
            onclick={() => (selectedId = node.id)}
          >
            <span class={`status-mark ${node.status}`}></span>
            <span class="node-copy">
              <strong>{node.name}</strong>
              <span class="mono">{node.id}</span>
            </span>
            <span class={`badge ${statusBadge(node.status)}`}>{node.status}</span>
          </button>
        {:else}
          <p class="muted empty-copy">No nodes match these filters.</p>
        {/each}
      </div>
    </section>

    <section class="panel detail-panel">
      {#if selectedNode}
        <div class="panel-header">
          <div>
            <div class="eyebrow">{branchTitle(selectedNode.branch)} · {selectedNode.kind}</div>
            <h2 style="margin-top:.3rem">{selectedNode.name}</h2>
            <p class="panel-sub mono">{selectedNode.id}</p>
          </div>
          <span class={`badge ${statusBadge(selectedNode.status)}`}>{selectedNode.status}</span>
        </div>
        <div class="panel-body detail-body">
          <div class="gate-box">
            <div class="row-between">
              <strong>Gate</strong>
              <span class={`badge ${selectedNode.progress.met ? 'badge-sage' : ''}`}>
                {selectedNode.progress.met ? 'met' : 'not met'}
              </span>
            </div>
            <p class="gate-text">{gateText(selectedNode)}</p>
            <div class="progress-track">
              <span class="progress-fill" style={`width:${gateWidth(selectedNode)}%`}></span>
            </div>
            {#if selectedNode.kind === 'checkpoint'}
              <div class="checkpoint-line">
                <span class={`badge ${checkpointBadge(selectedNode.progress.checkpoint_status)}`}>
                  {selectedNode.progress.checkpoint_status ?? 'not-attempted'}
                </span>
                {#if selectedNode.progress.score !== null}
                  <span class="mono">
                    {selectedNode.progress.score}{#if selectedNode.progress.max_score !== null} / {selectedNode.progress.max_score}{/if}
                  </span>
                {/if}
                {#if selectedNode.progress.attempted_at}
                  <span class="muted mono">{formatDate(selectedNode.progress.attempted_at)}</span>
                {/if}
              </div>
              {#if selectedNode.progress.note}
                <p class="muted checkpoint-note">{selectedNode.progress.note}</p>
              {/if}
            {:else if selectedNode.gate.checkpoint}
              <p class="hint checkpoint-note">Also requires: {selectedNode.gate.checkpoint}</p>
            {/if}
          </div>

          <div class="detail-section">
            <div class="eyebrow">Prerequisites</div>
            {#if prerequisites.length}
              <div class="chip-row">
                {#each prerequisites as item (item.id)}
                  <button
                    class="chip link-chip"
                    type="button"
                    onclick={() => (selectedId = item.id)}
                  >
                    {item.node?.name ?? item.id}
                  </button>
                {/each}
              </div>
            {:else}
              <p class="muted detail-copy">No prerequisites — this is an entry point.</p>
            {/if}
          </div>

          <div class="detail-section">
            <div class="eyebrow">Unlocks</div>
            {#if unlocks.length}
              <div class="chip-row">
                {#each unlocks as item (item.id)}
                  <button
                    class="chip link-chip"
                    type="button"
                    onclick={() => (selectedId = item.id)}
                  >
                    {item.node?.name ?? item.id}
                  </button>
                {/each}
              </div>
            {:else}
              <p class="muted detail-copy">Nothing downstream of this node.</p>
            {/if}
          </div>

          <div class="detail-section">
            <div class="eyebrow">Problems ({selectedNode.problems.length})</div>
            {#each selectedNode.problems as problem (problem.id)}
              <div class="problem-row">
                <span class="problem-mark" class:solved={problem.solved}>
                  <Icon name={problem.solved ? 'check' : 'clock'} size={13} />
                </span>
                <span class="problem-copy">
                  <strong class="mono">{problem.id}</strong>
                  <span>{truncate(problem.statement || 'No statement recorded', 170)}</span>
                </span>
                {#if problem.stars}<span class="badge badge-amber">★ {problem.stars}</span>{/if}
                {#if problem.solved}<span class="badge badge-sage">solved</span>{/if}
              </div>
            {:else}
              <p class="muted detail-copy">No problems attached to this node.</p>
            {/each}
          </div>
        </div>
      {:else}
        <div class="panel-body">
          <EmptyState
            title="No node selected."
            description="Choose a node from the tree to see its gate, prerequisites, unlocks, and problem list."
            icon="book"
          />
        </div>
      {/if}
    </section>
  </div>
{/if}

<style>
  .summary-stats,
  .branch-panel,
  .filter-panel {
    margin-bottom: 1rem;
  }

  .branch-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(13rem, 1fr));
    gap: 0.8rem;
  }

  .branch-card {
    display: flex;
    flex-direction: column;
    gap: 0.55rem;
    padding: 0.9rem;
    border: 1px solid rgb(var(--line) / 0.8);
    border-radius: 0.75rem;
    color: rgb(var(--ink));
    background: rgb(var(--paper) / 0.55);
    text-align: left;
    transition: border-color 150ms ease, background 150ms ease;
  }

  .branch-card:hover,
  .branch-card.active {
    border-color: rgb(var(--accent) / 0.55);
    background: rgb(var(--accent-soft) / 0.55);
  }

  .branch-card strong {
    font-family: 'Newsreader Variable', Georgia, serif;
    font-size: 1.02rem;
  }

  .branch-description {
    color: rgb(var(--muted));
    font-size: 0.72rem;
    line-height: 1.45;
  }

  .branch-counts {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
  }

  .progress-track {
    display: block;
    height: 0.24rem;
    overflow: hidden;
    border-radius: 999px;
    background: rgb(var(--line) / 0.6);
  }

  .progress-fill {
    display: block;
    height: 100%;
    border-radius: inherit;
    background: rgb(var(--sage) / 0.65);
  }

  .filter-grid {
    display: grid;
    grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr) minmax(0, 1fr);
    gap: 1rem;
  }

  .tree-grid {
    display: grid;
    grid-template-columns: minmax(16rem, 0.8fr) minmax(0, 1.2fr);
    align-items: start;
    gap: 1rem;
  }

  .node-list {
    max-height: 40rem;
    overflow-y: auto;
  }

  .node-row {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    width: 100%;
    padding: 0.65rem 0.55rem;
    border: 1px solid transparent;
    border-radius: 0.6rem;
    color: rgb(var(--ink));
    background: transparent;
    text-align: left;
  }

  .node-row + .node-row {
    margin-top: 0.2rem;
  }

  .node-row:hover {
    background: rgb(var(--line) / 0.25);
  }

  .node-row.selected {
    border-color: rgb(var(--accent) / 0.35);
    background: rgb(var(--accent-soft) / 0.6);
  }

  .status-mark {
    flex: 0 0 auto;
    width: 0.5rem;
    height: 0.5rem;
    border-radius: 50%;
    background: rgb(var(--line));
  }

  .status-mark.mastered {
    background: rgb(var(--sage));
  }

  .status-mark.available {
    background: rgb(var(--accent));
  }

  .status-mark.locked {
    background: #b6ad9e;
  }

  .node-copy {
    display: flex;
    flex: 1;
    flex-direction: column;
    min-width: 0;
    line-height: 1.35;
  }

  .node-copy strong {
    overflow: hidden;
    font-size: 0.8rem;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .node-copy .mono {
    overflow: hidden;
    color: rgb(var(--muted));
    font-size: 0.58rem;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .panel-sub {
    margin-top: 0.35rem;
    font-size: 0.68rem;
  }

  .empty-copy,
  .detail-copy {
    padding: 0.8rem 0.15rem;
    font-size: 0.78rem;
  }

  .detail-body {
    display: flex;
    flex-direction: column;
    gap: 1.15rem;
  }

  .gate-box {
    padding: 0.9rem 1rem;
    border: 1px solid rgb(var(--line) / 0.75);
    border-radius: 0.7rem;
    background: rgb(var(--paper) / 0.5);
  }

  .gate-text {
    margin: 0.3rem 0 0.6rem;
    font-size: 0.8rem;
  }

  .checkpoint-line {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.5rem;
    margin-top: 0.7rem;
    font-size: 0.74rem;
  }

  .checkpoint-note {
    margin-top: 0.4rem;
    font-size: 0.72rem;
  }

  .detail-section {
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
  }

  .chip-row {
    display: flex;
    flex-wrap: wrap;
    gap: 0.4rem;
  }

  .link-chip {
    cursor: pointer;
  }

  .link-chip:hover {
    border-color: rgb(var(--accent) / 0.5);
    color: rgb(var(--accent));
  }

  .problem-row {
    display: flex;
    align-items: flex-start;
    gap: 0.65rem;
    padding: 0.6rem 0.1rem;
    border-bottom: 1px solid rgb(var(--line) / 0.55);
  }

  .problem-row:last-child {
    border-bottom: 0;
  }

  .problem-mark {
    display: grid;
    flex: 0 0 auto;
    place-items: center;
    width: 1.4rem;
    height: 1.4rem;
    border-radius: 50%;
    color: rgb(var(--muted));
    background: rgb(var(--line) / 0.3);
  }

  .problem-mark.solved {
    color: rgb(var(--sage));
    background: rgb(var(--sage) / 0.12);
  }

  .problem-copy {
    display: flex;
    flex: 1;
    flex-direction: column;
    min-width: 0;
    line-height: 1.4;
  }

  .problem-copy strong {
    font-size: 0.72rem;
  }

  .problem-copy span {
    color: rgb(var(--muted));
    font-size: 0.74rem;
  }

  @media (max-width: 1000px) {
    .filter-grid,
    .tree-grid {
      grid-template-columns: minmax(0, 1fr);
    }

    .node-list {
      max-height: 24rem;
    }
  }
</style>
