import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiClient, ApiError, errorMessage, exportEntries } from './api';
import type { ExportList } from './types';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe('ApiClient', () => {
  it('parses JSON responses', async () => {
    const fetchMock = vi.fn(async () => json({ decks: [], next_cursor: null }));
    const client = new ApiClient({
      baseUrl: '/api/v1',
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    const result = await client.listDecks();

    expect(result).toEqual({ decks: [], next_cursor: null });
    expect(fetchMock).toHaveBeenCalledOnce();
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/decks?limit=50', expect.anything());
  });

  it('queues apkg imports and polls their job status', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ status: 'queued', job_id: 'job-1' }, 202))
      .mockResolvedValueOnce(
        json({
          job_id: 'job-1',
          status: 'completed',
          kind: 'apkg',
          merged: { decks: 1, cards: 4 },
        }),
      );
    const client = new ApiClient({
      baseUrl: '/api/v1',
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    const queued = await client.importApkg(new File(['x'], 'sample.apkg'));
    const final = await client.importJob(queued.job_id);

    expect(queued).toEqual({ status: 'queued', job_id: 'job-1' });
    expect(final.merged).toEqual({ decks: 1, cards: 4 });
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/import/apkg');
    expect(fetchMock.mock.calls[1][0]).toBe('/api/v1/import/job-1');
  });

  it('lists available card tags for the Review menu', async () => {
    const fetchMock = vi.fn(async (_url: string, _init?: RequestInit) =>
      json({
        tags: [
          { name: 'judo', card_count: 184 },
          { name: 'Tachi-waza', card_count: 68 },
        ],
        deck_id: 1793553340384,
      }),
    );
    const client = new ApiClient({
      baseUrl: '/api/v1',
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    const menu = await client.listCardTags(1793553340384);

    expect(menu.tags[0]).toEqual({ name: 'judo', card_count: 184 });
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/cards/tags?deck_id=1793553340384',
      expect.anything(),
    );
  });

  it('retries a failed GET and returns the next successful response', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        json({ error: { code: 'internal_error', message: 'try again' } }, 500),
      )
      .mockResolvedValueOnce(json({ decks: [], next_cursor: null }));
    const client = new ApiClient({
      baseUrl: '/api/v1',
      fetchImpl: fetchMock as unknown as typeof fetch,
      timeoutMs: 1_000,
    });

    const result = await client.listDecks();

    expect(result.decks).toEqual([]);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('does not retry non-5xx errors and exposes the API error envelope', async () => {
    const fetchMock = vi.fn(async () =>
      json({ error: { code: 'not_found', message: 'Deck not found' } }, 404),
    );
    const client = new ApiClient({
      baseUrl: '/api/v1',
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    await expect(client.getCard(9)).rejects.toMatchObject({
      status: 404,
      code: 'not_found',
      message: 'Deck not found',
    });
    expect(fetchMock).toHaveBeenCalledOnce();
  });

  it('serializes JSON request bodies and skips cursor pagination when exhausted', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        json({
          decks: [{ id: 1, name: 'One' }],
          next_cursor: 'cursor-2',
        }),
      )
      .mockResolvedValueOnce(
        json({
          decks: [{ id: 2, name: 'Two' }],
          next_cursor: null,
        }),
      )
      .mockResolvedValueOnce(json({ id: 3, name: 'Linear Algebra' }));
    const client = new ApiClient({
      baseUrl: '/api/v1',
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    const decks = await client.listAllDecks();
    await client.createDeck('Linear Algebra');

    expect(decks.map((deck) => deck.name)).toEqual(['One', 'Two']);
    const createCall = fetchMock.mock.calls[2];
    expect(createCall[0]).toBe('/api/v1/decks');
    expect(createCall[1]?.method).toBe('POST');
    expect(createCall[1]?.body).toBe(JSON.stringify({ name: 'Linear Algebra' }));
    expect((createCall[1]?.headers as Headers).get('content-type')).toBe('application/json');
  });

  it('sends tag filters to the session planner', async () => {
    const fetchMock = vi.fn(async (_url: string, _init?: RequestInit) =>
      json({ session_id: 's1', queue: [], max_cards: 5, easy_day_factor: 1, cooldown_seconds: 0, sibling_key: null }),
    );
    const client = new ApiClient({
      baseUrl: '/api/v1',
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    await client.createSession({ tags: 'judo tachi-waza', tagMatch: 'all', max_cards: 5 });

    expect(fetchMock).toHaveBeenCalledOnce();
    const call = fetchMock.mock.calls[0];
    expect(call[0]).toBe('/api/v1/scheduler/session');
    expect(JSON.parse(String(call[1]?.body))).toEqual({
      max_cards: 5,
      tags: 'judo tachi-waza',
      tag_match: 'all',
    });
  });

  it('undoes a review by id', async () => {
    const body = {
      ok: true,
      review_id: 7,
      card_id: 3,
      card: {
        id: 3,
        note_id: 2,
        deck_id: 1,
        ord: 0,
        due: null,
        source: 'apkg',
        flds: 'front\x1fback',
        sfld: 'front',
        tags: '',
        deck_name: 'Deck',
      },
    };
    const fetchMock = vi.fn(async (_url: string, _init?: RequestInit) => json(body));
    const client = new ApiClient({
      baseUrl: '/api/v1',
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    const result = await client.undoReview(7);

    expect(result).toEqual(body);
    const call = fetchMock.mock.calls[0];
    expect(call[0]).toBe('/api/v1/reviews/7/undo');
    expect(call[1]?.method).toBe('POST');
  });

  it('encodes day-plan tag filters as query parameters', async () => {
    const fetchMock = vi.fn(async (_url: string, _init?: RequestInit) =>
      json({
        generated_at: '2026-11-18T00:00:00Z',
        reviews: { backlog: 0, queue: [] },
        skills: { available_nodes: 1, next: [] },
        proposal: [],
        policy: { solve_first: true, reviews_required_before_solving: false, note: '' },
        max_cards: 20,
        deck_id: null,
        tags: ['tachi waza', 'judo'],
        tag_match: 'all',
      }),
    );
    const client = new ApiClient({
      baseUrl: '/api/v1',
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    const plan = await client.getDayPlan({
      tags: ['tachi waza', 'judo'],
      tagMatch: 'all',
      maxCards: 20,
    });

    expect(plan.tags).toEqual(['tachi waza', 'judo']);
    expect(fetchMock.mock.calls[0][0]).toBe(
      '/api/v1/scheduler/plan?max_cards=20&tags=tachi+waza%2Cjudo&tag_match=all',
    );
  });

  it('wraps network failures as ApiError values', async () => {
    const fetchMock = vi.fn(async () => {
      throw new TypeError('offline');
    });
    const client = new ApiClient({
      baseUrl: '/api/v1',
      fetchImpl: fetchMock as unknown as typeof fetch,
      timeoutMs: 1_000,
    });

    const error = await client.health().catch((reason: unknown) => reason);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 0,
      code: 'network_error',
      message: 'Could not reach the API.',
    });
  });
});

describe('error helpers', () => {
  it('extracts a readable message from ApiError and Error', () => {
    expect(errorMessage(new ApiError('Nope', 500, 'internal_error'))).toBe('Nope');
    expect(errorMessage(new Error('Boom'))).toBe('Boom');
    expect(errorMessage('unknown')).toBe('Something went wrong.');
  });
});

describe('exportEntries', () => {
  it('returns the newest export first', () => {
    const list: ExportList = {
      exports: [
        {
          export_id: 'old',
          manifest: {
            export_id: 'old',
            created_at: '2026-01-01T00:00:00Z',
            created_by: 'system',
            scopes: [],
            unsupported_scopes: [],
            files: [],
            schema_versions: {},
            includes_secrets: false,
          },
        },
        {
          export_id: 'new',
          manifest: {
            export_id: 'new',
            created_at: '2026-02-01T00:00:00Z',
            created_by: 'system',
            scopes: [],
            unsupported_scopes: [],
            files: [],
            schema_versions: {},
            includes_secrets: false,
          },
        },
      ],
    };

    expect(exportEntries(list).map((entry) => entry.export_id)).toEqual(['new', 'old']);
  });
});
