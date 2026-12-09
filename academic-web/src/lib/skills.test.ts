import { describe, expect, it } from 'vitest';
import {
  assessSolutionDraft,
  computeLayers,
  layoutSkillTree,
  loadSolutionDraft,
  saveSolutionDraft,
  solutionDraftKey,
} from './skills';

type Node = { id: string; branch: string; prereq: string[] };

function node(id: string, prereq: string[] = [], branch = 'b'): Node {
  return { id, branch, prereq };
}

const diamond: Node[] = [
  node('root'),
  node('left', ['root']),
  node('right', ['root']),
  node('join', ['left', 'right']),
];

describe('computeLayers', () => {
  it('uses the longest path over prerequisites', () => {
    const layers = computeLayers(diamond);
    expect(layers.get('root')).toBe(0);
    expect(layers.get('left')).toBe(1);
    expect(layers.get('right')).toBe(1);
    expect(layers.get('join')).toBe(2);
  });

  it('ignores prerequisites that are not part of the selected nodes', () => {
    const layers = computeLayers([node('child', ['missing'])]);
    expect(layers.get('child')).toBe(0);
  });

  it('does not hang on a cycle', () => {
    const layers = computeLayers([node('a', ['b']), node('b', ['a'])]);
    expect(layers.size).toBe(2);
  });
});

describe('layoutSkillTree', () => {
  const layout = layoutSkillTree({
    nodes: diamond,
    edges: [
      { source: 'root', target: 'left' },
      { source: 'root', target: 'right' },
      { source: 'left', target: 'join' },
      { source: 'right', target: 'join' },
    ],
  });

  it('places every node once, to the right of its prerequisites', () => {
    expect(layout.nodes).toHaveLength(4);
    const byId = new Map(layout.nodes.map((position) => [position.id, position]));
    expect(byId.get('root')!.x).toBeLessThan(byId.get('left')!.x);
    expect(byId.get('left')!.x).toBe(byId.get('right')!.x);
    expect(byId.get('join')!.x).toBeGreaterThan(byId.get('left')!.x);
    expect(layout.layers).toBe(3);
  });

  it('separates nodes within a column', () => {
    const byId = new Map(layout.nodes.map((position) => [position.id, position]));
    const left = byId.get('left')!;
    const right = byId.get('right')!;
    const [top, bottom] = left.y < right.y ? [left, right] : [right, left];
    expect(bottom.y - top.y).toBeGreaterThanOrEqual(left.height);
  });

  it('draws one bezier edge per known edge and sizes the canvas', () => {
    expect(layout.edges).toHaveLength(4);
    expect(layout.edges.every((edge) => edge.path.startsWith('M '))).toBe(true);
    expect(layout.width).toBeGreaterThan(0);
    expect(layout.height).toBeGreaterThan(0);
    const maxRight = Math.max(...layout.nodes.map((n) => n.x + n.width));
    expect(layout.width).toBeGreaterThanOrEqual(maxRight);
  });

  it('skips edges whose endpoints were filtered out', () => {
    const filtered = layoutSkillTree({
      nodes: diamond.filter((item) => item.id !== 'join'),
      edges: [{ source: 'left', target: 'join' }],
    });
    expect(filtered.edges).toHaveLength(0);
  });
});

describe('solution drafts', () => {
  function memoryStorage(): { getItem: (key: string) => string | null; setItem: (key: string, value: string) => void; removeItem: (key: string) => void; size: () => number } {
    const values = new Map<string, string>();
    return {
      getItem: (key) => values.get(key) ?? null,
      setItem: (key, value) => void values.set(key, value),
      removeItem: (key) => void values.delete(key),
      size: () => values.size,
    };
  }

  it('keys drafts per problem', () => {
    expect(solutionDraftKey('hencl@05:d1')).toBe('academic-os:skill-draft:hencl@05:d1');
    expect(solutionDraftKey('hencl@05:d2')).not.toBe(solutionDraftKey('hencl@05:d1'));
  });

  it('round-trips a draft and clears blank ones', () => {
    const storage = memoryStorage();
    expect(loadSolutionDraft(storage, 'p1')).toBe('');
    saveSolutionDraft(storage, 'p1', 'Let $x=2$.');
    expect(loadSolutionDraft(storage, 'p1')).toBe('Let $x=2$.');
    saveSolutionDraft(storage, 'p1', '   ');
    expect(loadSolutionDraft(storage, 'p1')).toBe('');
    expect(storage.size()).toBe(0);
  });

  it('survives storage that throws', () => {
    const broken = {
      getItem: () => {
        throw new Error('denied');
      },
      setItem: () => {
        throw new Error('denied');
      },
      removeItem: () => {
        throw new Error('denied');
      },
    };
    expect(loadSolutionDraft(broken, 'p1')).toBe('');
    expect(() => saveSolutionDraft(broken, 'p1', 'draft')).not.toThrow();
  });
});

describe('assessSolutionDraft', () => {
  it('flags empty drafts', () => {
    expect(assessSolutionDraft('  ').tone).toBe('error');
  });

  it('passes a formula plus a conclusion', () => {
    const result = assessSolutionDraft(
      'We compute $x^2 = 4$ for the given input and verify every step carefully. Therefore $\\boxed{2}$.',
    );
    expect(result.tone).toBe('pass');
  });

  it('warns when only one signal is present', () => {
    expect(
      assessSolutionDraft(
        'This is a longer note about the problem but it still has no formula and no real conclusion yet.',
      ).tone,
    ).toBe('warn');
  });

  it('flags a draft that is too short to be useful', () => {
    expect(assessSolutionDraft('todo').tone).toBe('error');
  });
});
