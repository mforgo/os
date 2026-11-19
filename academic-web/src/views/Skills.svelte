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
  type ViewMode = 'tree' | 'list';
  type LayoutNode = { node: SkillNode; x: number; y: number; depth: number };
  type LayoutEdge = {
    id: string;
    path: string;
    sourceId: string;
    targetId: string;
  };

  const NODE_W = 154;
  const NODE_H = 54;
  const X_GAP = 28;
  const Y_GAP = 118;
  const PAD = 36;

  let tree = $state<SkillTree | null>(null);
  let loading = $state(true);
  let error = $state('');
  let search = $state('');
  let branchFilter = $state('');
  let statusFilter = $state<StatusFilter>('all');
  let selectedId = $state<string | null>(null);
  let viewMode = $state<ViewMode>('tree');
  let zoom = $state(1);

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

  // Highlight the selected node plus its full ancestor/descendant chain.
  const highlightedIds = $derived.by(() => {
    const ids = new Set<string>();
    if (!selectedNode) return ids;
    ids.add(selectedNode.id);
    const walk = (start: SkillNode, key: 'prereq' | 'unlock'): void => {
      const queue = [start.id];
      while (queue.length) {
        const id = queue.shift() as string;
        const next = nodeById.get(id);
        if (!next) continue;
        for (const neighbour of next[key]) {
          if (!ids.has(neighbour)) {
            ids.add(neighbour);
            queue.push(neighbour);
          }
        }
      }
    };
    walk(selectedNode, 'prereq');
    walk(selectedNode, 'unlock');
    return ids;
  });

  // Layered top-down layout — the same mental model as a binary tree, but the
  // skill DAG can have multiple parents per level. Longest-path depth keeps
  // every prerequisite above the node it unlocks.
  const layout = $derived.by(() => {
    const visible = filteredNodes;
    const visibleIds = new Set(visible.map((node) => node.id));
    const depth = new Map(visible.map((node) => [node.id, 0]));
    const edges = tree?.edges ?? [];

    for (let pass = 0; pass < visible.length; pass += 1) {
      let changed = false;
      for (const edge of edges) {
        if (!visibleIds.has(edge.source) || !visibleIds.has(edge.target)) continue;
        const candidate = (depth.get(edge.source) ?? 0) + 1;
        if (candidate > (depth.get(edge.target) ?? 0)) {
          depth.set(edge.target, candidate);
          changed = true;
        }
      }
      if (!changed) break;
    }

    const branchOrder = new Map(branches.map((branch, index) => [branch.id, index]));
    const levels = new Map<number, SkillNode[]>();
    for (const node of visible) {
      const level = depth.get(node.id) ?? 0;
      levels.set(level, [...(levels.get(level) ?? []), node]);
    }
    for (const level of levels.values()) {
      level.sort(
        (a, b) =>
          (branchOrder.get(a.branch) ?? 99) - (branchOrder.get(b.branch) ?? 99) ||
          a.name.localeCompare(b.name),
      );
    }

    const maxCount = Math.max(1, ...[...levels.values()].map((level) => level.length));
    const maxDepth = Math.max(0, ...levels.keys());
    const pitch = NODE_W + X_GAP;
    const width = 2 * PAD + NODE_W + (maxCount - 1) * pitch;
    const height = 2 * PAD + NODE_H + maxDepth * Y_GAP;

    const positioned = new Map<string, LayoutNode>();
    for (const [level, levelNodes] of levels) {
      const offset = ((maxCount - levelNodes.length) * pitch) / 2;
      levelNodes.forEach((node, index) => {
        positioned.set(node.id, {
          node,
          depth: level,
          x: PAD + NODE_W / 2 + offset + index * pitch,
          y: PAD + NODE_H / 2 + level * Y_GAP,
        });
      });
    }

    const drawnEdges: LayoutEdge[] = [];
    for (const edge of edges) {
      const source = positioned.get(edge.source);
      const target = positioned.get(edge.target);
      if (!source || !target) continue;
      const sy = source.y + NODE_H / 2;
      const ty = target.y - NODE_H / 2;
      const mid = (sy + ty) / 2;
      drawnEdges.push({
        id: `${edge.source}->${edge.target}`,
        sourceId: edge.source,
        targetId: edge.target,
        path: `M ${source.x} ${sy} C ${source.x} ${mid}, ${target.x} ${mid}, ${target.x} ${ty}`,
      });
    }

    return {
      nodes: [...positioned.values()].sort((a, b) => a.depth - b.depth || a.x - b.x),
      edges: drawnEdges,
      width,
      height,
    };
  });

  function zoomBy(delta: number): void {
    zoom = Math.min(1.8, Math.max(0.5, Number((zoom + delta).toFixed(2))));
  }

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

  <div class="tree-grid" class:is-tree={viewMode === 'tree'}>
    <section class="panel node-panel">
      <div class="panel-header tree-header">
        <div>
          <div class="eyebrow">Tree</div>
          <h2 style="margin-top:.3rem">{filteredNodes.length} shown</h2>
        </div>
        <div class="view-tools">
          <div class="segmented" role="group" aria-label="Tree view mode">
            <button
              class:active={viewMode === 'tree'}
              type="button"
              aria-pressed={viewMode === 'tree'}
              onclick={() => (viewMode = 'tree')}
            >
              <Icon name="layers" size={13} /> Tree
            </button>
            <button
              class:active={viewMode === 'list'}
              type="button"
              aria-pressed={viewMode === 'list'}
              onclick={() => (viewMode = 'list')}
            >
              <Icon name="menu" size={13} /> List
            </button>
          </div>
          {#if viewMode === 'tree'}
            <div class="zoom-tools" role="group" aria-label="Tree zoom">
              <button type="button" aria-label="Zoom out" onclick={() => zoomBy(-0.2)}>−</button>
              <span class="mono">{Math.round(zoom * 100)}%</span>
              <button type="button" aria-label="Zoom in" onclick={() => zoomBy(0.2)}>+</button>
              <button class="reset-zoom" type="button" onclick={() => (zoom = 1)}>Reset</button>
            </div>
          {/if}
        </div>
      </div>

      {#if viewMode === 'tree'}
        <div class="panel-body tree-body">
          {#if layout.nodes.length}
            <div class="tree-viewport">
              <div
                class="tree-canvas"
                style={`width:${layout.width * zoom}px;height:${layout.height * zoom}px`}
              >
                <svg
                  class="tree-edges"
                  viewBox={`0 0 ${layout.width} ${layout.height}`}
                  preserveAspectRatio="none"
                  aria-hidden="true"
                >
                  {#each layout.edges as edge (edge.id)}
                    <path
                      d={edge.path}
                      class:active={highlightedIds.has(edge.sourceId) &&
                        highlightedIds.has(edge.targetId)}
                    />
                  {/each}
                </svg>

                {#each layout.nodes as item (item.node.id)}
                  <button
                    class="tree-node"
                    class:selected={selectedNode?.id === item.node.id}
                    class:dimmed={highlightedIds.size > 0 && !highlightedIds.has(item.node.id)}
                    style={`transform:translate(${item.x * zoom - NODE_W / 2}px,${item.y * zoom - NODE_H / 2}px) scale(${zoom})`}
                    type="button"
                    aria-pressed={selectedNode?.id === item.node.id}
                    title={`${item.node.name} (${item.node.status})`}
                    onclick={() => (selectedId = item.node.id)}
                  >
                    <span class="tree-node-top">
                      <span class={`status-mark ${item.node.status}`}></span>
                      <span class="tree-node-id mono">{item.node.id}</span>
                    </span>
                    <strong>{item.node.name}</strong>
                    {#if item.node.kind === 'checkpoint'}
                      <span class="tree-node-kind">checkpoint</span>
                    {/if}
                  </button>
                {/each}
              </div>
            </div>
            <p class="tree-hint muted">
              Top-down prerequisite tree. Scroll to explore; select a node to highlight its chain.
            </p>
          {:else}
            <p class="muted empty-copy">No nodes match these filters.</p>
          {/if}
        </div>
      {:else}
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
      {/if}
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

  .tree-grid.is-tree {
    grid-template-columns: minmax(0, 1.6fr) minmax(18rem, 0.85fr);
  }

  .tree-header {
    flex-wrap: wrap;
    align-items: center;
  }

  .view-tools {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.6rem;
  }

  .segmented {
    display: inline-flex;
    gap: 0.15rem;
    padding: 0.2rem;
    border: 1px solid rgb(var(--line) / 0.8);
    border-radius: 999px;
    background: rgb(var(--line) / 0.18);
  }

  .segmented button {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    padding: 0.32rem 0.7rem;
    border: 1px solid transparent;
    border-radius: 999px;
    color: rgb(var(--muted));
    font-size: 0.72rem;
    background: transparent;
  }

  .segmented button:hover {
    color: rgb(var(--ink));
  }

  .segmented button.active {
    border-color: rgb(var(--line) / 0.85);
    color: rgb(var(--ink));
    background: rgb(var(--surface));
    box-shadow: var(--shadow-sm);
  }

  .zoom-tools {
    display: inline-flex;
    align-items: center;
    overflow: hidden;
    border: 1px solid rgb(var(--line) / 0.8);
    border-radius: 0.55rem;
    background: rgb(var(--surface) / 0.7);
  }

  .zoom-tools button {
    min-width: 1.9rem;
    padding: 0.32rem 0.5rem;
    color: rgb(var(--ink));
    font-size: 0.75rem;
    background: transparent;
  }

  .zoom-tools button:hover {
    background: rgb(var(--line) / 0.3);
  }

  .zoom-tools .mono {
    min-width: 2.7rem;
    color: rgb(var(--muted));
    font-size: 0.66rem;
    text-align: center;
  }

  .zoom-tools .reset-zoom {
    border-left: 1px solid rgb(var(--line) / 0.8);
    font-size: 0.65rem;
  }

  .tree-body {
    padding: 0 1.35rem 1rem;
  }

  .tree-viewport {
    position: relative;
    max-height: 42rem;
    overflow: auto;
    border: 1px solid rgb(var(--line) / 0.75);
    border-radius: 0.85rem;
    background-color: rgb(var(--paper) / 0.45);
    background-image: radial-gradient(rgb(var(--line) / 0.65) 0.7px, transparent 0.7px);
    background-size: 18px 18px;
  }

  .tree-canvas {
    position: relative;
  }

  .tree-edges {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    overflow: visible;
    pointer-events: none;
  }

  .tree-edges path {
    fill: none;
    stroke: rgb(var(--line));
    stroke-width: 1.5;
    stroke-linecap: round;
    opacity: 0.85;
    transition: stroke 0.15s, stroke-width 0.15s, opacity 0.15s;
  }

  .tree-edges path.active {
    stroke: rgb(var(--accent));
    stroke-width: 2.25;
    opacity: 1;
  }

  .tree-node {
    position: absolute;
    top: 0;
    left: 0;
    z-index: 1;
    display: flex;
    flex-direction: column;
    gap: 0.12rem;
    width: 154px;
    height: 54px;
    padding: 0.42rem 0.58rem;
    border: 1px solid rgb(var(--line) / 0.9);
    border-radius: 0.65rem;
    color: rgb(var(--ink));
    background: rgb(var(--surface) / 0.96);
    box-shadow: 0 2px 6px rgb(var(--ink) / 0.07);
    text-align: left;
    transform-origin: 0 0;
    transition: opacity 0.15s, border-color 0.15s, box-shadow 0.15s, background 0.15s;
  }

  .tree-node:hover {
    z-index: 2;
    border-color: rgb(var(--accent) / 0.45);
    box-shadow: 0 4px 12px rgb(var(--ink) / 0.12);
  }

  .tree-node.selected {
    z-index: 3;
    border-color: rgb(var(--accent) / 0.8);
    background: rgb(var(--accent-soft) / 0.85);
    box-shadow: 0 0 0 2px rgb(var(--accent) / 0.22), 0 4px 12px rgb(var(--ink) / 0.12);
  }

  .tree-node.dimmed {
    opacity: 0.3;
  }

  .tree-node.dimmed:hover {
    opacity: 0.7;
  }

  .tree-node-top {
    display: flex;
    align-items: center;
    gap: 0.35rem;
    min-width: 0;
  }

  .tree-node-id {
    overflow: hidden;
    color: rgb(var(--muted));
    font-size: 0.56rem;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .tree-node strong {
    overflow: hidden;
    font-size: 0.72rem;
    line-height: 1.2;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .tree-node-kind {
    align-self: flex-start;
    margin-top: auto;
    padding: 0.03rem 0.28rem;
    border-radius: 0.3rem;
    color: rgb(var(--amber));
    background: rgb(var(--amber) / 0.1);
    font-size: 0.5rem;
    font-weight: 600;
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }

  .tree-hint {
    margin: 0.65rem 0 0;
    font-size: 0.7rem;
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
    .tree-grid,
    .tree-grid.is-tree {
      grid-template-columns: minmax(0, 1fr);
    }

    .tree-viewport,
    .node-list {
      max-height: 24rem;
    }
  }
</style>
