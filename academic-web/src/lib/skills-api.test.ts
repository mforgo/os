import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiClient } from './api';
import type { SkillNode, SkillTree } from './types';

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'content-type': 'application/json' },
  });
}

function client(fetchImpl: typeof fetch): ApiClient {
  return new ApiClient({ baseUrl: '/api/v1', fetchImpl });
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe('skills API client', () => {
  it('reads the whole skill tree without mutating progress', async () => {
    const tree: SkillTree = {
      branches: [
        {
          id: 'foundations',
          title: 'Foundations',
          description: 'Entry ring',
          data_version: 1,
          synced_at: '2026-11-18T00:00:00Z',
          node_count: 1,
          counts: { mastered: 0, available: 1, locked: 0 },
        },
      ],
      nodes: [],
      edges: [],
      summary: {
        nodes: 1,
        mastered: 0,
        available: 1,
        locked: 0,
        solved_problems: 0,
        checkpoints_passed: 0,
        branches: 1,
        edges: 0,
      },
    };
    const fetchMock = vi.fn(async (_url: string, _init?: RequestInit) => json(tree));

    const result = await client(fetchMock as unknown as typeof fetch).getSkillTree();

    expect(result).toEqual(tree);
    expect(fetchMock).toHaveBeenCalledOnce();
    const call = fetchMock.mock.calls[0];
    expect(call[0]).toBe('/api/v1/skills');
    expect(call[1]?.method).toBe('GET');
  });

  it('encodes node ids when reading a single node', async () => {
    const node: SkillNode = {
      id: 'la/g000',
      branch: 'lingebra',
      name: 'Linear algebra',
      tags: [],
      kind: 'skill',
      prereq: ['t000-school-algebra'],
      unlock: [],
      gate: { min_solved: 5, min_stars: 1, checkpoint: null },
      sources: [],
      problems: [],
      status: 'locked',
      progress: {
        solved: 0,
        stars: 0,
        required_solved: 5,
        required_stars: 1,
        met: false,
        checkpoint_status: null,
        score: null,
        max_score: null,
        attempted_at: null,
        note: '',
      },
    };
    const fetchMock = vi.fn(async (_url: string, _init?: RequestInit) => json(node));

    const result = await client(fetchMock as unknown as typeof fetch).getSkillNode('la/g000');

    expect(result).toEqual(node);
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/skills/la%2Fg000');
    expect(fetchMock.mock.calls[0][1]?.method).toBe('GET');
  });
});
