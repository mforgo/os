<script lang="ts">
  import { onMount } from 'svelte';
  import EmptyState from '../lib/components/EmptyState.svelte';
  import Icon from '../lib/components/Icon.svelte';
  import Modal from '../lib/components/Modal.svelte';
  import PageHeader from '../lib/components/PageHeader.svelte';
  import Spinner from '../lib/components/Spinner.svelte';
  import StatCard from '../lib/components/StatCard.svelte';
  import { api, errorMessage } from '../lib/api';
  import { renderRichText } from '../lib/content';
  import {
    assessSolutionDraft,
    layoutSkillTree,
    loadSolutionDraft,
    saveSolutionDraft,
    type SolutionTone,
  } from '../lib/skills';
  import { toasts } from '../lib/stores/toasts.svelte';
  import type {
    SkillCheckpointStatus,
    SkillNode,
    SkillProblem,
    SkillSource,
    SkillTree,
  } from '../lib/types';

  let tree = $state<SkillTree | null>(null);
  let loading = $state(true);
  let loadError = $state('');
  let busy = $state(false);
  let selectedId = $state<string | null>(null);
  let activeBranch = $state('all');
  let solvingNodeId = $state<string | null>(null);
  let solvingProblemId = $state<string | null>(null);

  const selected = $derived(
    selectedId ? (tree?.nodes.find((node) => node.id === selectedId) ?? null) : null,
  );
  const nodesById = $derived(new Map((tree?.nodes ?? []).map((node) => [node.id, node])));
  const solvingNode = $derived(
    solvingNodeId ? (nodesById.get(solvingNodeId) ?? null) : null,
  );
  const solvingProblem = $derived(
    solvingNode && solvingProblemId
      ? (solvingNode.problems.find((problem) => problem.id === solvingProblemId) ?? null)
      : null,
  );
  const branches = $derived(tree?.branches ?? []);
  const visibleNodes = $derived(
    (tree?.nodes ?? []).filter(
      (node) => activeBranch === 'all' || node.branch === activeBranch,
    ),
  );
  const visibleIds = $derived(new Set(visibleNodes.map((node) => node.id)));
  const visibleEdges = $derived(
    (tree?.edges ?? []).filter(
      (edge) => visibleIds.has(edge.source) && visibleIds.has(edge.target),
    ),
  );
  const layout = $derived(
    layoutSkillTree({ nodes: visibleNodes, edges: visibleEdges }),
  );
  const activeBranchTitle = $derived(
    activeBranch === 'all'
      ? 'All branches'
      : (branches.find((branch) => branch.id === activeBranch)?.title ?? activeBranch),
  );

  let checkpointStatus = $state<SkillCheckpointStatus>('not-attempted');
  let checkpointScore = $state('');
  let checkpointMax = $state('');
  let checkpointNote = $state('');
  let solutionDraft = $state('');
  let solutionCheck = $state('');
  let solutionTone = $state<SolutionTone>('idle');
  let showOfficialSolution = $state(false);

  $effect(() => {
    const node = selected;
    if (!node || node.kind !== 'checkpoint') return;
    checkpointStatus = node.progress.checkpoint_status ?? 'not-attempted';
    checkpointScore = node.progress.score != null ? String(node.progress.score) : '';
    checkpointMax = node.progress.max_score != null ? String(node.progress.max_score) : '';
    checkpointNote = node.progress.note ?? '';
  });

  function firstSelection(nodes: SkillNode[]): string | null {
    return (
      nodes.find((node) => node.status === 'available')?.id ??
      nodes[0]?.id ??
      null
    );
  }

  async function load(): Promise<void> {
    loading = true;
    loadError = '';
    try {
      const next = await api.getSkillTree();
      tree = next;
      if (!selectedId || !next.nodes.some((node) => node.id === selectedId)) {
        selectedId = firstSelection(next.nodes);
      }
    } catch (error) {
      loadError = errorMessage(error);
    } finally {
      loading = false;
    }
  }

  async function reload(): Promise<void> {
    const previous = selectedId;
    const next = await api.getSkillTree();
    tree = next;
    selectedId = next.nodes.some((node) => node.id === previous)
      ? previous
      : firstSelection(next.nodes);
  }

  function selectNode(nodeId: string): void {
    const node = nodesById.get(nodeId);
    if (node && activeBranch !== 'all' && node.branch !== activeBranch) {
      activeBranch = 'all';
    }
    selectedId = nodeId;
  }

  function setBranch(branch: string): void {
    activeBranch = branch;
    if (!visibleNodes.some((node) => node.id === selectedId)) {
      selectedId = firstSelection(visibleNodes);
    }
  }

  function localDraftStorage(): Storage | null {
    try {
      return typeof localStorage === 'undefined' ? null : localStorage;
    } catch {
      return null;
    }
  }

  function openProblem(node: SkillNode, problem: SkillProblem): void {
    solvingNodeId = node.id;
    solvingProblemId = problem.id;
    const storage = localDraftStorage();
    solutionDraft = storage ? loadSolutionDraft(storage, problem.id) : '';
    solutionCheck = '';
    solutionTone = 'idle';
    showOfficialSolution = false;
  }

  function openProblemFor(problem: SkillProblem): void {
    if (selected) openProblem(selected, problem);
  }

  function closeProblem(): void {
    solvingNodeId = null;
    solvingProblemId = null;
  }

  function updateDraft(value: string): void {
    solutionDraft = value;
    const storage = localDraftStorage();
    if (storage && solvingProblem) {
      saveSolutionDraft(storage, solvingProblem.id, value);
    }
  }

  function nextOpenProblem(node: SkillNode): SkillProblem | null {
    return node.problems.find((problem) => !problem.solved) ?? node.problems[0] ?? null;
  }

  async function toggleProblem(
    problem: SkillProblem,
    options: { evidence?: string } = {},
  ): Promise<void> {
    if (busy) return;
    busy = true;
    try {
      if (problem.solved) {
        await api.unmarkProblemSolved(problem.id);
        toasts.success(`Unmarked ${problem.id}`);
      } else {
        const evidence = options.evidence?.trim() ?? '';
        await api.markProblemSolved(problem.id, { evidence });
        toasts.success(`Solved ${problem.id}`);
      }
      await reload();
    } catch (error) {
      toasts.error(errorMessage(error));
    } finally {
      busy = false;
    }
  }

  function solveFromWindow(problem: SkillProblem): void {
    void toggleProblem(problem, { evidence: solutionDraft });
  }

  async function saveCheckpoint(node: SkillNode): Promise<void> {
    if (busy) return;
    const score = checkpointScore.trim() === '' ? null : Number(checkpointScore);
    const maxScore = checkpointMax.trim() === '' ? null : Number(checkpointMax);
    if (score !== null && !Number.isFinite(score)) {
      toasts.error('Score must be a number.');
      return;
    }
    if (maxScore !== null && !Number.isFinite(maxScore)) {
      toasts.error('Max score must be a number.');
      return;
    }
    busy = true;
    try {
      await api.recordSkillCheckpoint(node.id, {
        status: checkpointStatus,
        score,
        max_score: maxScore,
        note: checkpointNote,
      });
      toasts.success(
        checkpointStatus === 'not-attempted'
          ? 'Checkpoint attempt cleared'
          : 'Checkpoint saved',
      );
      await reload();
    } catch (error) {
      toasts.error(errorMessage(error));
    } finally {
      busy = false;
    }
  }

  function gateLabel(node: SkillNode): string {
    if (node.kind === 'checkpoint') {
      return node.progress.met ? 'checkpoint passed' : 'checkpoint';
    }
    const required = node.progress.required_solved;
    const stars = node.progress.required_stars ?? 0;
    const starText = stars > 0 ? ` · ★${node.progress.stars}/${stars}` : '';
    return `${node.progress.solved}/${required ?? '–'} solved${starText}`;
  }

  function statusLabel(status: string): string {
    if (status === 'mastered') return 'Mastered';
    if (status === 'available') return 'Available';
    return 'Locked';
  }

  function sourceLabel(source: SkillSource): string {
    const ref = typeof source.ref === 'string' ? source.ref : 'source';
    const lecture = source.lecture;
    return lecture != null ? `${ref} · ${lecture}` : ref;
  }

  const problemStar = (stars: number): string => (stars > 0 ? '★'.repeat(stars) : '·');

  function provenanceLabel(provenance: string): string {
    switch (provenance) {
      case 'official':
        return 'Official solution';
      case 'official-hint':
        return 'Official answer / hint';
      case 'official-answer':
        return 'Official answer key';
      case 'authored':
        return 'Written for this app — not official';
      default:
        return 'Solution';
    }
  }

  function provenanceTone(provenance: string): string {
    return provenance === 'authored' ? 'amber' : 'sage';
  }

  function renderMarkdownPreview(raw: string): string {
    const trimmed = raw.trim();
    if (!trimmed) {
      return '<p class="empty-preview">Write your draft solution here in Markdown or LaTeX. The preview updates as you type.</p>'
    }

    const escaped = trimmed
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;');

    const lines = escaped.split('\n');
    const blocks: string[] = [];
    let paragraph: string[] = [];
    let listItems: string[] = [];
    let orderedItems: string[] = [];

    const flushParagraph = (): void => {
      if (!paragraph.length) return;
      blocks.push(`<p>${paragraph.join(' ')}</p>`);
      paragraph = [];
    };

    const flushList = (): void => {
      if (listItems.length) {
        blocks.push(`<ul>${listItems.join('')}</ul>`);
        listItems = [];
      }
      if (orderedItems.length) {
        blocks.push(`<ol>${orderedItems.join('')}</ol>`);
        orderedItems = [];
      }
    };
    const inline = (value: string): string =>
      value
        .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
        .replace(/\*(.+?)\*/g, '<em>$1</em>')
        .replace(/`([^`]+)`/g, '<code>$1</code>');

    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (!line) {
        flushParagraph();
        flushList();
        continue;
      }
      if (/^#{1,6}\s+/.test(line)) {
        flushParagraph();
        flushList();
        const level = line.match(/^#+/)?.[0].length ?? 1;
        const heading = line.replace(/^#{1,6}\s+/, '');
        blocks.push(`<h${level}>${inline(heading)}</h${level}>`);
        continue;
      }
      if (/^[-*]\s+/.test(line)) {
        flushParagraph();
        listItems.push(`<li>${inline(line.replace(/^[-*]\s+/, ''))}</li>`);
        continue;
      }
      if (/^\d+\.\s+/.test(line)) {
        flushParagraph();
        orderedItems.push(`<li>${inline(line.replace(/^\d+\.\s+/, ''))}</li>`);
        continue;
      }
      if (/^>\s?/.test(line)) {
        flushParagraph();
        flushList();
        blocks.push(`<blockquote>${inline(line.replace(/^>\s?/, ''))}</blockquote>`);
        continue;
      }
      paragraph.push(inline(line));
    }

    flushParagraph();
    flushList();

    const html = blocks.join('');
    return html ? renderRichText(html) : '<p class="empty-preview">Write a little more to preview it here.</p>'
  }

  function checkSolution(): void {
    const assessment = assessSolutionDraft(solutionDraft);
    solutionTone = assessment.tone;
    solutionCheck = assessment.message;
  }

  function clearSolution(): void {
    updateDraft('');
    solutionCheck = '';
    solutionTone = 'idle';
  }

  onMount(load);
</script>

<PageHeader
  eyebrow="Curriculum"
  title="Skills."
  lede="Solve the cited problems to master a skill and unlock what depends on it. Hard problems carry stars — some gates need them."
>
  <button class="btn btn-secondary btn-sm" onclick={() => void load()} disabled={loading || busy}>
    <Icon name="refresh" size={14} /> Refresh
  </button>
</PageHeader>

{#if loading}
  <div class="panel">
    <div class="panel-body skill-loading"><Spinner size={20} label="Loading skills" /> Reading the tree…</div>
  </div>
{:else if loadError}
  <div class="alert alert-error" role="alert">
    <Icon name="alert" size={17} />
    <div>
      <strong>Could not load the skill tree.</strong>
      <p>{loadError}</p>
      <button class="btn btn-secondary btn-sm" onclick={() => void load()}>Try again</button>
    </div>
  </div>
{:else if tree}
  <div class="grid grid-4 skill-stats">
    <StatCard
      label="Mastered"
      value={`${tree.summary.mastered}/${tree.summary.nodes}`}
      detail="Gate met, branch unlocked"
      icon="book"
      tone="sage"
    />
    <StatCard
      label="Available"
      value={tree.summary.available}
      detail="Prerequisites met, gate open"
      icon="flame"
      tone="amber"
    />
    <StatCard
      label="Problems solved"
      value={tree.summary.solved_problems}
      detail={`${tree.summary.edges} dependency edges`}
      icon="cards"
      tone="accent"
    />
    <StatCard
      label="Checkpoints"
      value={tree.summary.checkpoints_passed}
      detail="Passed written / oral gates"
      icon="archive"
      tone="ink"
    />
  </div>

  <div class="branch-bar" role="tablist" aria-label="Skill branches">
    <button
      class="branch-tab"
      class:active={activeBranch === 'all'}
      role="tab"
      aria-selected={activeBranch === 'all'}
      onclick={() => setBranch('all')}
    >
      All branches
      <span class="badge">{tree.summary.nodes}</span>
    </button>
    {#each branches as branch}
      <button
        class="branch-tab"
        class:active={activeBranch === branch.id}
        role="tab"
        aria-selected={activeBranch === branch.id}
        onclick={() => setBranch(branch.id)}
      >
        {branch.title}
        <span class="badge">{branch.counts.mastered}/{branch.node_count}</span>
      </button>
    {/each}
  </div>

  {#if visibleNodes.length === 0}
    <EmptyState
      title="No skills in this branch"
      description="Pick another branch or reload the datasets."
      icon="book"
    />
  {:else}
    <div class="skill-workspace">
      <section class="panel tree-panel" aria-label={`${activeBranchTitle} skill map`}>
        <div class="panel-header">
          <div>
            <h2>{activeBranchTitle}</h2>
            <p class="hint">
              {visibleNodes.length} nodes · {visibleEdges.length} edges · scroll to explore
            </p>
          </div>
          <div class="legend">
            <span class="legend-item"><i class="dot mastered"></i> mastered</span>
            <span class="legend-item"><i class="dot available"></i> available</span>
            <span class="legend-item"><i class="dot locked"></i> locked</span>
          </div>
        </div>
        <div class="tree-scroll">
          <div
            class="tree-canvas"
            style={`width:${layout.width}px;height:${layout.height}px`}
          >
            <svg
              class="tree-edges"
              width={layout.width}
              height={layout.height}
              aria-hidden="true"
            >
              {#each layout.edges as edge (edge.source + '->' + edge.target)}
                <path d={edge.path} />
              {/each}
            </svg>
            {#each layout.nodes as position (position.id)}
              {@const node = nodesById.get(position.id)}
              {#if node}
                <button
                  type="button"
                  class="skill-node status-{node.status} kind-{node.kind}"
                  class:selected={selectedId === node.id}
                  style={`left:${position.x}px;top:${position.y}px;width:${position.width}px;height:${position.height}px`}
                  aria-pressed={selectedId === node.id}
                  onclick={() => selectNode(node.id)}
                >
                  <span class="skill-node-top">
                    <span class="dot {node.status}"></span>
                    <span class="skill-status">{statusLabel(node.status)}</span>
                    {#if node.kind === 'checkpoint'}<span class="skill-kind">gate</span>{/if}
                  </span>
                  <span class="skill-name">{node.name}</span>
                  <span class="skill-meta">{gateLabel(node)}</span>
                </button>
              {/if}
            {/each}
          </div>
        </div>
      </section>

      <aside class="panel detail-panel" aria-label="Skill details">
        {#if selected}
          <div class="panel-header">
            <div>
              <div class="eyebrow">
                {branches.find((branch) => branch.id === selected.branch)?.title ?? selected.branch}
              </div>
              <h2>{selected.name}</h2>
            </div>
            <span class="badge badge-{selected.status === 'mastered' ? 'sage' : selected.status === 'available' ? 'amber' : 'rose'}">
              {statusLabel(selected.status)}
            </span>
          </div>
          <div class="panel-body detail-body">
            <p class="mono skill-id">{selected.id}</p>
            {#if selected.tags.length}
              <div class="tag-row">
                {#each selected.tags as tag}<span class="chip">{tag}</span>{/each}
              </div>
            {/if}

            {#if selected.kind === 'checkpoint'}
              <div class="gate-box">
                <span class="label">Gate</span>
                <p>{selected.gate.checkpoint ?? 'Checkpoint assessment'}</p>
                {#if selected.progress.attempted_at}
                  <p class="hint">
                    Last attempt {selected.progress.attempted_at} · {selected.progress.checkpoint_status}
                    {#if selected.progress.score != null}
                      · {selected.progress.score}{#if selected.progress.max_score != null}/{selected.progress.max_score}{/if}
                    {/if}
                  </p>
                {/if}
              </div>
              <form
                class="checkpoint-form"
                onsubmit={(event) => {
                  event.preventDefault();
                  void saveCheckpoint(selected);
                }}
              >
                <div class="form-grid">
                  <div class="field">
                    <label class="label" for="checkpoint-status">Result</label>
                    <select
                      id="checkpoint-status"
                      class="select"
                      bind:value={checkpointStatus}
                      disabled={busy}
                    >
                      <option value="not-attempted">Not attempted</option>
                      <option value="failed">Failed</option>
                      <option value="passed">Passed</option>
                    </select>
                  </div>
                  <div class="score-fields">
                    <div class="field">
                      <label class="label" for="checkpoint-score">Score</label>
                      <input
                        id="checkpoint-score"
                        class="input"
                        inputmode="decimal"
                        placeholder="–"
                        bind:value={checkpointScore}
                        disabled={busy}
                      />
                    </div>
                    <div class="field">
                      <label class="label" for="checkpoint-max">Max</label>
                      <input
                        id="checkpoint-max"
                        class="input"
                        inputmode="decimal"
                        placeholder="–"
                        bind:value={checkpointMax}
                        disabled={busy}
                      />
                    </div>
                  </div>
                </div>
                <div class="field">
                  <label class="label" for="checkpoint-note">Note</label>
                  <input
                    id="checkpoint-note"
                    class="input"
                    placeholder="e.g. 1. zápočtová písemka"
                    bind:value={checkpointNote}
                    disabled={busy}
                  />
                </div>
                <button class="btn btn-primary btn-sm" type="submit" disabled={busy}>
                  <Icon name="check" size={14} /> Save checkpoint
                </button>
              </form>
            {:else}
              <div class="gate-box">
                <span class="label">Gate</span>
                <div class="gate-meter">
                  <div>
                    <strong>{selected.progress.solved}</strong>
                    <span class="hint"> / {selected.progress.required_solved ?? '–'} solved</span>
                  </div>
                  <div>
                    <strong>★ {selected.progress.stars}</strong>
                    <span class="hint"> / {selected.progress.required_stars ?? 0} stars</span>
                  </div>
                  <span class="badge badge-{selected.progress.met ? 'sage' : 'amber'}">
                    {selected.progress.met ? 'met' : 'open'}
                  </span>
                </div>
              </div>

              <div class="section-head">
                <span class="label">Problems</span>
                <span class="hint">{selected.problems.length} cited</span>
              </div>
              <ul class="problem-list">
                {#each selected.problems as problem (problem.id)}
                  <li class="problem-item">
                    <button
                      type="button"
                      class="problem-toggle"
                      class:solved={problem.solved}
                      aria-pressed={problem.solved}
                      aria-label={problem.solved
                        ? `Unmark ${problem.id} solved`
                        : `Mark ${problem.id} solved`}
                      title={problem.solved ? 'Unmark solved' : 'Mark solved'}
                      disabled={busy}
                      onclick={() => void toggleProblem(problem)}
                    >
                      <span class="problem-check">
                        {#if problem.solved}<Icon name="check" size={12} />{/if}
                      </span>
                    </button>
                    <button
                      type="button"
                      class="problem-row"
                      class:solved={problem.solved}
                      onclick={() => openProblemFor(problem)}
                    >
                      <span class="problem-id mono">{problem.id}</span>
                      <span class="problem-stars" aria-label={`${problem.stars} stars`}>
                        {problemStar(problem.stars)}
                      </span>
                      <span class="problem-cta">
                        {problem.solved ? 'Review' : 'Solve'}
                        <Icon name="arrow-right" size={12} />
                      </span>
                    </button>
                  </li>
                {/each}
              </ul>
              {#if selected.problems.length}
                {@const next = nextOpenProblem(selected)}
                {#if next}
                  <button
                    class="btn btn-primary btn-sm solve-open"
                    type="button"
                    onclick={() => openProblemFor(next)}
                  >
                    <Icon name="edit" size={14} /> Open solving window
                  </button>
                {/if}
              {/if}
            {/if}

            {#if selected.kind !== 'checkpoint'}
              <div class="solve-hint">
                <div class="section-head">
                  <span class="label">Solving window</span>
                  <span class="hint">Markdown + LaTeX</span>
                </div>
                <p class="hint">
                  Pick a problem to open the focused solving window. Drafts are saved on this
                  device and attached as evidence when you mark the problem solved.
                </p>
              </div>
            {/if}

            {#if selected.prereq.length}
              <div class="link-block">
                <span class="label">Requires</span>
                <div class="link-row">
                  {#each selected.prereq as id}
                    <button
                      type="button"
                      class="chip chip-link"
                      onclick={() => selectNode(id)}
                    >
                      {nodesById.get(id)?.name ?? id}
                    </button>
                  {/each}
                </div>
              </div>
            {/if}

            {#if selected.unlock.length}
              <div class="link-block">
                <span class="label">Unlocks</span>
                <div class="link-row">
                  {#each selected.unlock as id}
                    <button
                      type="button"
                      class="chip chip-link"
                      onclick={() => selectNode(id)}
                    >
                      {nodesById.get(id)?.name ?? id}
                    </button>
                  {/each}
                </div>
              </div>
            {/if}

            {#if selected.sources.length}
              <div class="link-block">
                <span class="label">Sources</span>
                <div class="link-row">
                  {#each selected.sources as source}<span class="chip mono">{sourceLabel(source)}</span>{/each}
                </div>
              </div>
            {/if}
          </div>
        {:else}
          <div class="panel-body">
            <EmptyState
              title="Pick a skill"
              description="Select a node on the map to see its gate and cited problems."
              icon="book"
            />
          </div>
        {/if}
      </aside>
    </div>
  {/if}
{/if}

<Modal
  open={solvingNode !== null && solvingProblem !== null}
  title={solvingProblem ? `Solve ${solvingProblem.id}` : 'Solve a problem'}
  subtitle={solvingNode
    ? `${solvingNode.name} · ${branches.find((branch) => branch.id === solvingNode?.branch)?.title ?? solvingNode.branch}`
    : ''}
  wide
  onclose={closeProblem}
>
  {#if solvingNode && solvingProblem}
    <div class="solve-meta">
      <span
        class="badge badge-{solvingNode.status === 'mastered'
          ? 'sage'
          : solvingNode.status === 'available'
            ? 'amber'
            : 'rose'}"
      >
        {statusLabel(solvingNode.status)}
      </span>
      <span class="badge badge-{solvingProblem.solved ? 'sage' : 'amber'}">
        {solvingProblem.solved ? 'solved' : 'open'}
      </span>
      <span class="chip">{problemStar(solvingProblem.stars)} stars</span>
      <span class="hint solve-gate">{gateLabel(solvingNode)}</span>
    </div>

    <div class="problem-card">
      <p class="mono">{solvingProblem.id}</p>
      {#if solvingProblem.statement}
        <div class="rich-text problem-statement">
          {@html renderMarkdownPreview(solvingProblem.statement)}
        </div>
      {:else}
        <p>
          The source text for this problem has not been imported yet. Open the
          source below to read it, then work it here — formula previews render live,
          so <code>{'$\\frac{a}{b}$'}</code> is typeset as you write.
        </p>
      {/if}
      {#if solvingNode.sources.length}
        <p class="hint">{solvingNode.sources.map(sourceLabel).join(' · ')}</p>
      {/if}
    </div>

    <details class="official-solution" bind:open={showOfficialSolution}>
      <summary>
        <span>Show official solution</span>
        {#if solvingProblem.solution}
          <span class="badge badge-{provenanceTone(solvingProblem.solution_provenance)}">
            {provenanceLabel(solvingProblem.solution_provenance)}
          </span>
        {:else}
          <span class="badge">Not published</span>
        {/if}
      </summary>
      {#if solvingProblem.solution}
        <div class="official-body">
          {#if solvingProblem.solution_provenance === 'authored'}
            <p class="hint authored-note">
              The source publishes no answer key for this problem. This solution
              was written for this app and is not an official solution — use it
              as a check, not as an authority.
            </p>
          {/if}
          <div class="rich-text problem-statement">
            {@html renderMarkdownPreview(solvingProblem.solution)}
          </div>
          {#if solvingProblem.solution_source}
            <p class="hint">
              Source:
              <a href={solvingProblem.solution_source} target="_blank" rel="noreferrer">
                {solvingProblem.solution_source}
              </a>
            </p>
          {/if}
        </div>
      {:else}
        <p class="hint official-body">
          No official solution or answer key is published for this problem.
          Mark it solved once your own written solution is ready.
        </p>
      {/if}
    </details>

    <div class="solution-grid">
      <label class="field solution-field" for="skill-solution-window">
        <span class="label">Your solution</span>
        <textarea
          id="skill-solution-window"
          class="textarea"
          value={solutionDraft}
          oninput={(event) => updateDraft(event.currentTarget.value)}
          placeholder="# heading\n\nLet $x=2$. Then $x^2=4$.\n\n$$\boxed{4}$$"
        ></textarea>
      </label>

      <div class="preview-box">
        <span class="label">Preview</span>
        <div class="rich-text solution-preview">
          {@html renderMarkdownPreview(solutionDraft)}
        </div>
      </div>
    </div>

    <div class="solution-actions">
      <button class="btn btn-primary btn-sm" type="button" onclick={checkSolution}>
        <Icon name="check" size={14} /> Check draft
      </button>
      <button class="btn btn-secondary btn-sm" type="button" onclick={clearSolution}>
        Clear
      </button>
      <span class="hint draft-hint">Draft saves automatically on this device</span>
    </div>

    {#if solutionCheck}
      <div class="check-banner {solutionTone}">
        {solutionCheck}
      </div>
    {/if}
  {/if}

  {#snippet footer()}
    <button class="btn btn-ghost" type="button" onclick={closeProblem}>Close</button>
    {#if solvingProblem}
      {@const problem = solvingProblem}
      <button
        class="btn {problem.solved ? 'btn-secondary' : 'btn-primary'}"
        type="button"
        onclick={() => solveFromWindow(problem)}
        disabled={busy}
      >
        {#if busy}<Spinner size={14} />{/if}
        {problem.solved ? 'Unmark solved' : 'Mark solved'}
      </button>
    {/if}
  {/snippet}
</Modal>

<style>
  .skill-stats {
    margin-bottom: 1rem;
  }

  .skill-loading {
    display: flex;
    align-items: center;
    gap: 0.8rem;
    color: rgb(var(--muted));
    font-size: 0.85rem;
  }

  .branch-bar {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem;
    margin-bottom: 1rem;
  }

  .branch-tab {
    display: inline-flex;
    align-items: center;
    gap: 0.55rem;
    padding: 0.5rem 0.8rem;
    border: 1px solid rgb(var(--line));
    border-radius: 0.7rem;
    color: rgb(var(--muted));
    background: rgb(var(--surface) / 0.75);
    font-size: 0.78rem;
    font-weight: 600;
    cursor: pointer;
    transition:
      color 150ms ease,
      border-color 150ms ease,
      background 150ms ease;
  }

  .branch-tab:hover {
    color: rgb(var(--ink));
    border-color: rgb(var(--accent) / 0.4);
  }

  .branch-tab.active {
    color: rgb(var(--accent));
    border-color: rgb(var(--accent) / 0.5);
    background: rgb(var(--accent-soft) / 0.6);
  }

  .skill-workspace {
    display: grid;
    grid-template-columns: minmax(0, 1.55fr) minmax(300px, 1fr);
    gap: 1rem;
    align-items: start;
  }

  .tree-panel {
    overflow: hidden;
  }

  .tree-panel .panel-header {
    align-items: flex-start;
  }

  .legend {
    display: flex;
    flex-wrap: wrap;
    gap: 0.7rem;
    color: rgb(var(--muted));
    font-size: 0.66rem;
  }

  .legend-item {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
  }

  .tree-scroll {
    overflow: auto;
    max-height: 72vh;
    padding: 0.4rem;
    background:
      radial-gradient(circle, rgb(var(--line) / 0.55) 1px, transparent 1px) 0 0 / 22px 22px,
      rgb(var(--surface) / 0.45);
  }

  .tree-canvas {
    position: relative;
  }

  .tree-edges {
    position: absolute;
    inset: 0;
    pointer-events: none;
  }

  .tree-edges path {
    fill: none;
    stroke: rgb(var(--line));
    stroke-width: 1.5;
  }

  .skill-node {
    position: absolute;
    display: flex;
    flex-direction: column;
    gap: 0.2rem;
    padding: 0.55rem 0.65rem;
    text-align: left;
    border: 1px solid rgb(var(--line));
    border-radius: 0.7rem;
    background: rgb(var(--surface));
    box-shadow: var(--shadow-sm);
    cursor: pointer;
    transition:
      transform 140ms ease,
      border-color 140ms ease,
      box-shadow 140ms ease;
  }

  .skill-node:hover {
    transform: translateY(-1px);
    border-color: rgb(var(--accent) / 0.45);
  }

  .skill-node.selected {
    border-color: rgb(var(--accent));
    box-shadow: 0 0 0 3px rgb(var(--accent) / 0.14);
  }

  .skill-node.status-mastered {
    background: rgb(var(--sage) / 0.09);
    border-color: rgb(var(--sage) / 0.35);
  }

  .skill-node.status-available {
    background: rgb(var(--amber) / 0.08);
    border-color: rgb(var(--amber) / 0.4);
  }

  .skill-node.status-locked {
    color: rgb(var(--muted));
    background: rgb(var(--surface) / 0.65);
    opacity: 0.82;
  }

  .skill-node.kind-checkpoint {
    border-style: dashed;
  }

  .skill-node-top {
    display: flex;
    align-items: center;
    gap: 0.35rem;
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.56rem;
    letter-spacing: 0.06em;
    text-transform: uppercase;
  }

  .skill-status {
    color: rgb(var(--muted));
  }

  .skill-kind {
    margin-left: auto;
    color: rgb(var(--accent));
  }

  .skill-name {
    display: -webkit-box;
    overflow: hidden;
    font-size: 0.72rem;
    font-weight: 600;
    line-height: 1.28;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
  }

  .skill-meta {
    margin-top: auto;
    color: rgb(var(--muted));
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.58rem;
  }

  .dot {
    width: 0.5rem;
    height: 0.5rem;
    flex: 0 0 auto;
    border-radius: 50%;
    background: rgb(var(--muted));
  }

  .dot.mastered {
    background: rgb(var(--sage));
  }

  .dot.available {
    background: rgb(var(--amber));
  }

  .dot.locked {
    background: rgb(var(--line));
  }

  .detail-panel {
    position: sticky;
    top: 1rem;
    overflow: hidden;
  }

  .detail-panel .panel-header h2 {
    font-size: 1rem;
    line-height: 1.25;
  }

  .detail-body {
    display: flex;
    flex-direction: column;
    gap: 0.85rem;
    max-height: 74vh;
    overflow: auto;
  }

  .skill-id {
    color: rgb(var(--muted));
    font-size: 0.64rem;
  }

  .tag-row,
  .link-row {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
  }

  .chip-link {
    color: rgb(var(--ink));
    cursor: pointer;
  }

  .chip-link:hover {
    border-color: rgb(var(--accent) / 0.5);
    color: rgb(var(--accent));
  }

  .gate-box {
    padding: 0.7rem 0.75rem;
    border-radius: 0.65rem;
    background: rgb(var(--accent-soft) / 0.35);
  }

  .gate-box p {
    margin: 0.3rem 0 0;
    font-size: 0.75rem;
    line-height: 1.5;
  }

  .gate-meter {
    display: flex;
    align-items: center;
    gap: 0.9rem;
    margin-top: 0.3rem;
    font-size: 0.8rem;
  }

  .gate-meter .badge {
    margin-left: auto;
  }

  .section-head {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
  }

  .problem-list {
    display: flex;
    flex-direction: column;
    gap: 0.28rem;
    margin: 0;
    padding: 0;
    list-style: none;
  }

  .problem-item {
    display: flex;
    align-items: stretch;
    gap: 0.35rem;
  }

  .problem-toggle {
    display: grid;
    place-items: center;
    width: 2rem;
    padding: 0;
    flex: 0 0 auto;
    border: 1px solid rgb(var(--line));
    border-radius: 0.5rem;
    background: rgb(var(--surface) / 0.6);
    cursor: pointer;
  }

  .problem-toggle:hover:not(:disabled) {
    border-color: rgb(var(--accent) / 0.5);
  }

  .problem-toggle.solved {
    border-color: rgb(var(--sage));
    background: rgb(var(--sage) / 0.08);
  }

  .problem-row {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    flex: 1;
    min-width: 0;
    width: 100%;
    padding: 0.34rem 0.45rem;
    border: 1px solid transparent;
    border-radius: 0.5rem;
    color: rgb(var(--ink));
    background: rgb(var(--surface) / 0.6);
    text-align: left;
    cursor: pointer;
  }

  .problem-card {
    padding: 0.75rem 0.85rem;
    margin-bottom: 0.85rem;
    border-radius: 0.8rem;
    border: 1px solid rgb(var(--line));
    background: rgb(var(--surface) / 0.7);
    color: rgb(var(--muted));
  }

  .problem-card p {
    margin: 0.25rem 0;
  }

  .problem-statement {
    margin: 0.4rem 0 0.55rem;
    color: rgb(var(--text));
  }

  .problem-statement :global(p) {
    margin: 0.35rem 0;
  }

  .official-solution {
    margin: 0 0 0.85rem;
    border: 1px solid rgb(var(--line));
    border-radius: 0.8rem;
    background: rgb(var(--surface) / 0.7);
    overflow: hidden;
  }

  .official-solution summary {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.5rem;
    padding: 0.65rem 0.85rem;
    color: rgb(var(--ink));
    font-size: 0.8rem;
    font-weight: 600;
    cursor: pointer;
    list-style: none;
    user-select: none;
  }

  .official-solution summary::-webkit-details-marker {
    display: none;
  }

  .official-solution summary::before {
    content: '▸';
    color: rgb(var(--accent));
    font-size: 0.72rem;
    transition: transform 150ms ease;
  }

  .official-solution[open] summary::before {
    transform: rotate(90deg);
  }

  .official-solution summary .badge {
    margin-left: auto;
  }

  .official-body {
    padding: 0 0.85rem 0.75rem;
  }

  .official-body > :first-child {
    margin-top: 0;
  }

  .authored-note {
    padding: 0.55rem 0.65rem;
    border-radius: 0.6rem;
    border: 1px solid rgb(245 158 11 / 0.4);
    background: rgb(245 158 11 / 0.1);
    color: rgb(186 120 10);
  }

  .official-body a {
    color: rgb(var(--accent));
    text-decoration: underline;
    word-break: break-all;
  }

  .solution-grid {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
    gap: 0.9rem;
    margin-top: 0.75rem;
  }

  .solution-field {
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
  }

  .textarea {
    width: 100%;
    min-height: 220px;
    resize: vertical;
    border-radius: 0.8rem;
    border: 1px solid rgb(var(--line));
    background: rgb(var(--surface) / 0.7);
    color: rgb(var(--ink));
    padding: 0.8rem 0.9rem;
    font: inherit;
    line-height: 1.5;
  }

  .preview-box {
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
  }

  .solution-preview {
    min-height: 220px;
    padding: 0.8rem 0.9rem;
    border-radius: 0.8rem;
    border: 1px solid rgb(var(--line));
    background: rgb(var(--surface) / 0.7);
    overflow: auto;
  }

  .solution-preview :global(p),
  .solution-preview :global(ul),
  .solution-preview :global(ol),
  .solution-preview :global(blockquote),
  .solution-preview :global(h1),
  .solution-preview :global(h2),
  .solution-preview :global(h3),
  .solution-preview :global(h4),
  .solution-preview :global(h5),
  .solution-preview :global(h6) {
    margin: 0.35rem 0;
  }

  .empty-preview {
    color: rgb(var(--muted));
    font-style: italic;
  }

  .solution-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 0.6rem;
    margin-top: 0.8rem;
  }

  .check-banner {
    margin-top: 0.8rem;
    padding: 0.7rem 0.8rem;
    border-radius: 0.7rem;
    font-size: 0.8rem;
    border: 1px solid transparent;
  }

  .check-banner.idle {
    display: none;
  }

  .check-banner.warn {
    background: rgb(245 158 11 / 0.12);
    border-color: rgb(245 158 11 / 0.45);
    color: rgb(186 120 10);
  }

  .check-banner.pass {
    background: rgb(34 197 94 / 0.12);
    border-color: rgb(34 197 94 / 0.4);
    color: rgb(22 113 77);
  }

  .check-banner.error {
    background: rgb(239 68 68 / 0.12);
    border-color: rgb(239 68 68 / 0.45);
    color: rgb(153 27 27);
  }

  .problem-row:hover:not(:disabled) {
    border-color: rgb(var(--line));
    background: rgb(var(--surface));
  }

  .problem-row.solved {
    color: rgb(var(--sage));
    background: rgb(var(--sage) / 0.08);
  }

  .problem-check {
    display: grid;
    place-items: center;
    width: 1.05rem;
    height: 1.05rem;
    flex: 0 0 auto;
    border: 1px solid rgb(var(--line));
    border-radius: 0.3rem;
    color: rgb(var(--surface));
    background: rgb(var(--surface));
  }

  .problem-toggle.solved .problem-check {
    border-color: rgb(var(--sage));
    background: rgb(var(--sage));
  }

  .problem-id {
    flex: 1;
    font-size: 0.68rem;
  }

  .problem-cta {
    display: inline-flex;
    align-items: center;
    gap: 0.2rem;
    color: rgb(var(--muted));
    font-size: 0.64rem;
    font-weight: 600;
  }

  .problem-row:hover .problem-cta {
    color: rgb(var(--accent));
  }

  .solve-open {
    width: 100%;
    margin-top: 0.5rem;
    justify-content: center;
  }

  .solve-hint {
    padding-top: 0.9rem;
    border-top: 1px solid rgb(var(--line));
  }

  .solve-hint p {
    margin: 0.35rem 0 0;
    line-height: 1.5;
  }

  .solve-meta {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.45rem;
    margin-bottom: 0.75rem;
  }

  .solve-gate {
    margin-left: auto;
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.66rem;
  }

  .draft-hint {
    align-self: center;
    margin-left: auto;
  }

  .problem-stars {
    color: rgb(var(--amber));
    font-size: 0.68rem;
    letter-spacing: 0.05em;
  }

  .checkpoint-form {
    display: flex;
    flex-direction: column;
    gap: 0.6rem;
  }

  .score-fields {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 0.6rem;
  }

  .link-block {
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
  }

  @media (max-width: 1040px) {
    .skill-workspace {
      grid-template-columns: 1fr;
    }

    .detail-panel {
      position: static;
    }
  }

  @media (max-width: 720px) {
    .solution-grid {
      grid-template-columns: 1fr;
    }

    .draft-hint {
      width: 100%;
      margin-left: 0;
    }
  }

  @media (max-width: 640px) {
    .skill-stats {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }

    .form-grid {
      grid-template-columns: 1fr;
    }
  }
</style>
