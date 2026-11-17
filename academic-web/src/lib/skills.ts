import type { SkillNode } from './types';

/**
 * Lay out the skill DAG for the Skills page.
 *
 * A skill's layer is the longest path from a root over its `prereq` edges, so
 * a node always sits strictly to the right of everything it depends on. Within
 * a column nodes keep dataset order (stable), and each column is vertically
 * centred. The page draws the nodes as absolutely-positioned HTML and the
 * edges as an SVG layer underneath, so this helper returns plain geometry.
 */

export interface SkillLayoutInput {
  nodes: Array<Pick<SkillNode, 'id' | 'branch' | 'prereq'>>;
  edges: Array<{ source: string; target: string }>;
}

export interface SkillLayoutOptions {
  nodeWidth?: number;
  nodeHeight?: number;
  gapX?: number;
  gapY?: number;
  padding?: number;
}

export interface SkillPosition {
  id: string;
  layer: number;
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface SkillEdgeLayout {
  source: string;
  target: string;
  path: string;
}

export interface SkillLayout {
  nodes: SkillPosition[];
  edges: SkillEdgeLayout[];
  width: number;
  height: number;
  layers: number;
  nodeWidth: number;
  nodeHeight: number;
}

/**
 * Longest-path layer per node. A cycle (which the dataset validator forbids)
 * is broken defensively by treating the back-edge's target as layer 0.
 */
export function computeLayers(
  nodes: Array<Pick<SkillNode, 'id' | 'prereq'>>,
): Map<string, number> {
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const layers = new Map<string, number>();
  const visiting = new Set<string>();

  const visit = (id: string): number => {
    const cached = layers.get(id);
    if (cached !== undefined) return cached;
    const node = byId.get(id);
    if (!node || visiting.has(id)) return 0;
    visiting.add(id);
    let deepest = -1;
    for (const prereq of node.prereq) {
      if (!byId.has(prereq)) continue;
      deepest = Math.max(deepest, visit(prereq));
    }
    visiting.delete(id);
    const layer = deepest + 1;
    layers.set(id, layer);
    return layer;
  };

  for (const node of nodes) visit(node.id);
  return layers;
}

export function layoutSkillTree(
  tree: SkillLayoutInput,
  options: SkillLayoutOptions = {},
): SkillLayout {
  const nodeWidth = options.nodeWidth ?? 224;
  const nodeHeight = options.nodeHeight ?? 88;
  const gapX = options.gapX ?? 96;
  const gapY = options.gapY ?? 22;
  const padding = options.padding ?? 28;

  const layers = computeLayers(tree.nodes);
  const order = new Map(tree.nodes.map((node, index) => [node.id, index]));
  const columns = new Map<number, Array<Pick<SkillNode, 'id' | 'branch' | 'prereq'>>>();

  for (const node of tree.nodes) {
    const layer = layers.get(node.id) ?? 0;
    const column = columns.get(layer) ?? [];
    column.push(node);
    columns.set(layer, column);
  }

  for (const column of columns.values()) {
    column.sort((a, b) => {
      const byBranch = a.branch.localeCompare(b.branch);
      if (byBranch !== 0) return byBranch;
      return (order.get(a.id) ?? 0) - (order.get(b.id) ?? 0);
    });
  }

  const tallest = Math.max(1, ...Array.from(columns.values(), (column) => column.length));
  const columnHeight = tallest * nodeHeight + (tallest - 1) * gapY;
  const positions = new Map<string, SkillPosition>();
  const placed: SkillPosition[] = [];

  for (const [layer, column] of [...columns.entries()].sort((a, b) => a[0] - b[0])) {
    const used = column.length * nodeHeight + (column.length - 1) * gapY;
    const top = padding + (columnHeight - used) / 2;
    column.forEach((node, index) => {
      const position: SkillPosition = {
        id: node.id,
        layer,
        x: padding + layer * (nodeWidth + gapX),
        y: top + index * (nodeHeight + gapY),
        width: nodeWidth,
        height: nodeHeight,
      };
      positions.set(node.id, position);
      placed.push(position);
    });
  }

  const maxLayer = Math.max(0, ...layers.values());
  const width = padding * 2 + (maxLayer + 1) * nodeWidth + maxLayer * gapX;
  const height = padding * 2 + columnHeight;

  const edges: SkillEdgeLayout[] = [];
  for (const edge of tree.edges) {
    const source = positions.get(edge.source);
    const target = positions.get(edge.target);
    if (!source || !target) continue;
    const sx = source.x + source.width;
    const sy = source.y + source.height / 2;
    const tx = target.x;
    const ty = target.y + target.height / 2;
    const mid = (sx + tx) / 2;
    edges.push({
      source: edge.source,
      target: edge.target,
      path: `M ${sx} ${sy} C ${mid} ${sy}, ${mid} ${ty}, ${tx} ${ty}`,
    });
  }

  return {
    nodes: placed,
    edges,
    width,
    height,
    layers: maxLayer + 1,
    nodeWidth,
    nodeHeight,
  };
}

// -- solving window ---------------------------------------------------------

export type SolutionTone = 'idle' | 'pass' | 'warn' | 'error';

export interface SolutionAssessment {
  tone: SolutionTone;
  message: string;
}

const DRAFT_PREFIX = 'academic-os:skill-draft:';

/** Minimal slice of `Storage`, so the helpers stay easy to unit-test. */
export interface DraftStorage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

/** Stable per-problem key for the locally autosaved solving draft. */
export function solutionDraftKey(problemId: string): string {
  return `${DRAFT_PREFIX}${problemId}`;
}

export function loadSolutionDraft(storage: DraftStorage, problemId: string): string {
  try {
    return storage.getItem(solutionDraftKey(problemId)) ?? '';
  } catch {
    return '';
  }
}

export function saveSolutionDraft(
  storage: DraftStorage,
  problemId: string,
  value: string,
): void {
  try {
    if (value.trim()) {
      storage.setItem(solutionDraftKey(problemId), value);
    } else {
      storage.removeItem(solutionDraftKey(problemId));
    }
  } catch {
    // Private mode / quota exceeded: the draft still lives in component state.
  }
}

/**
 * Structural sanity check for a draft — not an autograder (design/09 §10
 * forbids that). It only nudges the writer toward a formula and a conclusion.
 */
export function assessSolutionDraft(raw: string): SolutionAssessment {
  const value = raw.trim();
  if (!value) {
    return { tone: 'error', message: 'Write something before checking.' };
  }

  const hasMath = /(\$\$|\\\[|\\\(|\$[^$\n]+\$|\\boxed\{|\frac\{|\sqrt\{)/.test(value);
  const hasConclusion = /(boxed|therefore|thus|hence|answer|final|so|=>|=)/i.test(value);
  const hasSubstance = value.split(/\s+/).filter(Boolean).length >= 12;

  if (hasMath && hasConclusion && hasSubstance) {
    return {
      tone: 'pass',
      message: 'This draft looks structurally complete and includes a final conclusion.',
    };
  }

  if (hasMath || hasConclusion || hasSubstance) {
    return {
      tone: 'warn',
      message:
        'The draft is partly there, but it still needs a final step or a clearer conclusion.',
    };
  }

  return {
    tone: 'error',
    message: 'This looks too short to be a meaningful solution yet.',
  };
}
