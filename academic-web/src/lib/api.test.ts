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

describe('Life OS time API', () => {
  function clientFor(fetchMock: ReturnType<typeof vi.fn>): ApiClient {
    return new ApiClient({
      baseUrl: '/api/v1',
      fetchImpl: fetchMock as unknown as typeof fetch,
    });
  }

  it('loads calendars and passes the event range and filters as query params', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ calendars: [] }))
      .mockResolvedValueOnce(json({ events: [] }));
    const client = clientFor(fetchMock);

    expect(await client.listCalendars()).toEqual({ calendars: [] });
    await client.listEvents({
      from: '2026-11-16T00:00:00',
      to: '2026-11-22T23:59:59',
      calendar: 3,
      q: 'exam',
    });

    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/time/calendars');
    const url = new URL(fetchMock.mock.calls[1][0] as string, 'http://localhost');
    expect(url.pathname).toBe('/api/v1/time/events');
    expect(Object.fromEntries(url.searchParams)).toMatchObject({
      from: '2026-11-16T00:00:00',
      to: '2026-11-22T23:59:59',
      calendar: '3',
      q: 'exam',
    });
  });

  it('creates local events, starts the single timer and stops a running entry', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ id: 7, title: 'Study' }))
      .mockResolvedValueOnce(json({ id: 11, ended_at: null }))
      .mockResolvedValueOnce(json({ id: 11, ended_at: '2026-11-17T10:00:00Z' }));
    const client = clientFor(fetchMock);

    await client.createEvent({ calendar_id: 1, title: 'Study', start_at: '2026-11-17T09:00:00' });
    await client.startTimer({ title: 'Writing' });
    await client.stopEntry(11);

    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/time/events');
    expect(fetchMock.mock.calls[0][1]?.method).toBe('POST');
    expect(JSON.parse(fetchMock.mock.calls[0][1]?.body as string)).toEqual({
      calendar_id: 1,
      title: 'Study',
      start_at: '2026-11-17T09:00:00',
    });
    expect(fetchMock.mock.calls[1][0]).toBe('/api/v1/time/entries/start');
    expect(JSON.parse(fetchMock.mock.calls[1][1]?.body as string)).toEqual({ title: 'Writing' });
    expect(fetchMock.mock.calls[2][0]).toBe('/api/v1/time/entries/11/stop');
    expect(fetchMock.mock.calls[2][1]?.method).toBe('POST');
  });

  it('sends money amounts as integer minor units and keeps ISO currencies', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ id: 1, name: 'George', currency: 'CZK' }))
      .mockResolvedValueOnce(json({ id: 9, amount_minor: -123456, currency: 'CZK' }));
    const client = clientFor(fetchMock);

    await client.createMoneyAccount({ name: 'George', kind: 'checking', currency: 'CZK' });
    await client.createMoneyTransaction({
      account_id: 1,
      amount_minor: -123456,
      description: 'Oběd · Lunch',
    });

    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/money/accounts');
    expect(JSON.parse(fetchMock.mock.calls[0][1]?.body as string)).toEqual({
      name: 'George',
      kind: 'checking',
      currency: 'CZK',
    });
    expect(fetchMock.mock.calls[1][0]).toBe('/api/v1/money/transactions');
    const body = JSON.parse(fetchMock.mock.calls[1][1]?.body as string);
    expect(body.amount_minor).toBe(-123456);
    expect(Number.isInteger(body.amount_minor)).toBe(true);
  });

  it('passes transaction filters, overview month and net-worth paths', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ transactions: [] }))
      .mockResolvedValueOnce(
        json({ month: '2026-11', income_minor: 0, expense_minor: 0, net_minor: 0, by_category: [], budgets: [] }),
      )
      .mockResolvedValueOnce(json({ total_minor: 0, currency: 'CZK', as_of: null, accounts: [] }))
      .mockResolvedValueOnce(json({ transactions: [] }));
    const client = clientFor(fetchMock);

    await client.listMoneyTransactions({
      from: '2026-11-01',
      to: '2026-11-30',
      account: 2,
      category: 4,
      q: 'test',
      limit: 50,
    });
    await client.getMoneyOverview('2026-11');
    await client.getNetWorth();
    await client.listUncategorized();

    const url = new URL(fetchMock.mock.calls[0][0] as string, 'http://localhost');
    expect(url.pathname).toBe('/api/v1/money/transactions');
    expect(Object.fromEntries(url.searchParams)).toEqual({
      from: '2026-11-01',
      to: '2026-11-30',
      account: '2',
      category: '4',
      q: 'test',
      limit: '50',
    });
    expect(fetchMock.mock.calls[1][0]).toBe('/api/v1/money/overview?month=2026-11');
    expect(fetchMock.mock.calls[2][0]).toBe('/api/v1/money/net-worth');
    expect(fetchMock.mock.calls[3][0]).toBe('/api/v1/money/uncategorized');
  });

  it('upserts one budget with PUT and reads recurring and insights', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ id: 3, category_id: 4, period: '2026-11', amount_minor: 500000 }))
      .mockResolvedValueOnce(json({ series: [] }))
      .mockResolvedValueOnce(json({ burn_rate_minor: 0, projected_month_end_minor: 0, category_drift: [], top_movers: [] }));
    const client = clientFor(fetchMock);

    await client.upsertMoneyBudget({
      category_id: 4,
      period: '2026-11',
      amount_minor: 500000,
      currency: 'CZK',
    });
    await client.listMoneyRecurring();
    await client.getMoneyInsights();

    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/money/budgets');
    expect(fetchMock.mock.calls[0][1]?.method).toBe('PUT');
    expect(JSON.parse(fetchMock.mock.calls[0][1]?.body as string)).toEqual({
      category_id: 4,
      period: '2026-11',
      amount_minor: 500000,
      currency: 'CZK',
    });
    expect(fetchMock.mock.calls[1][0]).toBe('/api/v1/money/recurring');
    expect(fetchMock.mock.calls[2][0]).toBe('/api/v1/money/insights');
  });

  it('requests agenda, free slots and summaries with the expected shapes', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ date: '2026-11-17', days: [] }))
      .mockResolvedValueOnce(json({ slots: [] }))
      .mockResolvedValueOnce(json({ total_minutes: 0, rows: [] }));
    const client = clientFor(fetchMock);

    await client.getAgenda('2026-11-17', 7);
    await client.getFreeSlots('2026-11-17T00:00:00', '2026-11-17T23:59:59', 30);
    await client.getTimeSummary({ from: '2026-11-11', to: '2026-11-17', group_by: 'day' });

    const agendaUrl = new URL(fetchMock.mock.calls[0][0] as string, 'http://localhost');
    expect(agendaUrl.pathname).toBe('/api/v1/time/agenda');
    expect(Object.fromEntries(agendaUrl.searchParams)).toEqual({ date: '2026-11-17', days: '7' });

    const slotsUrl = new URL(fetchMock.mock.calls[1][0] as string, 'http://localhost');
    expect(slotsUrl.pathname).toBe('/api/v1/time/free-slots');
    expect(slotsUrl.searchParams.get('minutes')).toBe('30');

    const summaryUrl = new URL(fetchMock.mock.calls[2][0] as string, 'http://localhost');
    expect(summaryUrl.pathname).toBe('/api/v1/time/summary');
    expect(summaryUrl.searchParams.get('group_by')).toBe('day');
  });
});

describe('Life OS body API', () => {
  function clientFor(fetchMock: ReturnType<typeof vi.fn>): ApiClient {
    return new ApiClient({
      baseUrl: '/api/v1',
      fetchImpl: fetchMock as unknown as typeof fetch,
    });
  }

  it('filters measurements and posts numeric values plus unit', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ measurements: [] }))
      .mockResolvedValueOnce(json({ id: 4, kind: 'weight_kg', value_num: 72.4, unit: 'kg' }));
    const client = clientFor(fetchMock);

    expect(
      await client.listBodyMeasurements({
        kind: 'weight_kg',
        from: '2026-11-01',
        to: '2026-11-17',
        limit: 50,
      }),
    ).toEqual({ measurements: [] });
    await client.createBodyMeasurement({
      kind: 'weight_kg',
      value_num: 72.4,
      unit: 'kg',
      recorded_date: '2026-11-17',
    });

    const url = new URL(fetchMock.mock.calls[0][0] as string, 'http://localhost');
    expect(url.pathname).toBe('/api/v1/body/measurements');
    expect(Object.fromEntries(url.searchParams)).toEqual({
      kind: 'weight_kg',
      from: '2026-11-01',
      to: '2026-11-17',
      limit: '50',
    });
    expect(fetchMock.mock.calls[1][0]).toBe('/api/v1/body/measurements');
    expect(fetchMock.mock.calls[1][1]?.method).toBe('POST');
    expect(JSON.parse(fetchMock.mock.calls[1][1]?.body as string)).toEqual({
      kind: 'weight_kg',
      value_num: 72.4,
      unit: 'kg',
      recorded_date: '2026-11-17',
    });
  });

  it('bulk-inserts measurements and reads a summary for a period and date', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ measurements: [{ id: 1 }], inserted: 1, duplicates: 2 }))
      .mockResolvedValueOnce(
        json({
          period: 'week',
          from: '2026-11-11',
          to: '2026-11-17',
          measurements: { weight_kg: { latest: 72.4, avg: 73.1, unit: 'kg' } },
          workouts: { count: 3, duration_min: 150, distance_m: 12000, training_load: 240, by_kind: [] },
          nutrition: { kcal: 8400, protein_g: 520, carbs_g: 900, fat_g: 210, entries: 18 },
        }),
      );
    const client = clientFor(fetchMock);

    const bulk = await client.bulkBodyMeasurements({
      measurements: [{ kind: 'steps', value_num: 9000, recorded_date: '2026-11-17' }],
    });
    const summary = await client.getBodySummary('week', '2026-11-17');

    expect(bulk).toMatchObject({ inserted: 1, duplicates: 2 });
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/body/measurements/bulk');
    expect(JSON.parse(fetchMock.mock.calls[0][1]?.body as string)).toEqual({
      measurements: [{ kind: 'steps', value_num: 9000, recorded_date: '2026-11-17' }],
    });
    expect(fetchMock.mock.calls[1][0]).toBe('/api/v1/body/summary?period=week&date=2026-11-17');
    expect(summary.measurements?.weight_kg?.avg).toBe(73.1);
    expect(summary.workouts.count).toBe(3);
  });

  it('creates, patches and deletes workouts and nutrition entries', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ workouts: [] }))
      .mockResolvedValueOnce(json({ id: 8, kind: 'run', title: 'Tempo' }))
      .mockResolvedValueOnce(json({ id: 8, rpe: 8 }))
      .mockResolvedValueOnce(json({ entries: [] }))
      .mockResolvedValueOnce(json({ id: 12, meal: 'lunch', kcal: 620 }))
      .mockResolvedValueOnce(json({ ok: true }));
    const client = clientFor(fetchMock);

    await client.listBodyWorkouts({ kind: 'run', limit: 20 });
    await client.createBodyWorkout({ kind: 'run', title: 'Tempo', duration_min: 45, rpe: 7 });
    await client.updateBodyWorkout(8, { rpe: 8 });
    await client.listBodyNutrition({ meal: 'lunch' });
    await client.createBodyNutrition({ meal: 'lunch', description: 'Rice', kcal: 620 });
    await client.deleteBodyNutrition(12);

    const workoutsUrl = new URL(fetchMock.mock.calls[0][0] as string, 'http://localhost');
    expect(workoutsUrl.pathname).toBe('/api/v1/body/workouts');
    expect(Object.fromEntries(workoutsUrl.searchParams)).toEqual({ kind: 'run', limit: '20' });
    expect(fetchMock.mock.calls[1][1]?.method).toBe('POST');
    expect(JSON.parse(fetchMock.mock.calls[1][1]?.body as string)).toMatchObject({
      kind: 'run',
      title: 'Tempo',
      rpe: 7,
    });
    expect(fetchMock.mock.calls[2][0]).toBe('/api/v1/body/workouts/8');
    expect(fetchMock.mock.calls[2][1]?.method).toBe('PATCH');
    const nutritionUrl = new URL(fetchMock.mock.calls[3][0] as string, 'http://localhost');
    expect(nutritionUrl.pathname).toBe('/api/v1/body/nutrition');
    expect(nutritionUrl.searchParams.get('meal')).toBe('lunch');
    expect(fetchMock.mock.calls[4][0]).toBe('/api/v1/body/nutrition');
    expect(fetchMock.mock.calls[5][0]).toBe('/api/v1/body/nutrition/12');
    expect(fetchMock.mock.calls[5][1]?.method).toBe('DELETE');
  });

  it('searches the offline food cache by query', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(json({ foods: [] }));
    const client = clientFor(fetchMock);

    expect(await client.searchBodyFoods('tvaroh')).toEqual({ foods: [] });
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/body/foods/search?q=tvaroh');
  });
});

describe('Life OS mind API', () => {
  function clientFor(fetchMock: ReturnType<typeof vi.fn>): ApiClient {
    return new ApiClient({
      baseUrl: '/api/v1',
      fetchImpl: fetchMock as unknown as typeof fetch,
    });
  }

  it('reads the journal index, one day and runs a reindex', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ entries: [] }))
      .mockResolvedValueOnce(json({ date: '2026-11-17', written: true, content: '# Den' }))
      .mockResolvedValueOnce(json({ indexed: 3, removed: 1, warnings: [] }));
    const client = clientFor(fetchMock);

    expect(await client.listJournal('2026-11-16', '2026-11-22')).toEqual({ entries: [] });
    const detail = await client.getJournalEntry('2026-11-17');
    expect(await client.reindexJournal()).toEqual({ indexed: 3, removed: 1, warnings: [] });

    const indexUrl = new URL(fetchMock.mock.calls[0][0] as string, 'http://localhost');
    expect(indexUrl.pathname).toBe('/api/v1/mind/journal');
    expect(Object.fromEntries(indexUrl.searchParams)).toEqual({
      from: '2026-11-16',
      to: '2026-11-22',
    });
    expect(fetchMock.mock.calls[1][0]).toBe('/api/v1/mind/journal/2026-11-17');
    expect(detail.content).toBe('# Den');
    expect(fetchMock.mock.calls[2][0]).toBe('/api/v1/mind/journal/reindex');
    expect(fetchMock.mock.calls[2][1]?.method).toBe('POST');
  });

  it('filters reading items and creates, patches and deletes them', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ items: [] }))
      .mockResolvedValueOnce(json({ id: 5, kind: 'book', title: 'Dune' }))
      .mockResolvedValueOnce(json({ id: 5, status: 'reading', progress_pct: 40 }))
      .mockResolvedValueOnce(json({ ok: true }));
    const client = clientFor(fetchMock);

    expect(
      await client.listReading({ kind: 'book', status: 'reading', q: 'Dune' }),
    ).toEqual({ items: [] });
    await client.createReading({ kind: 'book', title: 'Dune', status: 'planned' });
    await client.updateReading(5, { status: 'reading', progress_pct: 40 });
    await client.deleteReading(5);

    const listUrl = new URL(fetchMock.mock.calls[0][0] as string, 'http://localhost');
    expect(listUrl.pathname).toBe('/api/v1/mind/reading');
    expect(Object.fromEntries(listUrl.searchParams)).toEqual({
      kind: 'book',
      status: 'reading',
      q: 'Dune',
    });
    expect(fetchMock.mock.calls[1][1]?.method).toBe('POST');
    expect(JSON.parse(fetchMock.mock.calls[1][1]?.body as string)).toEqual({
      kind: 'book',
      title: 'Dune',
      status: 'planned',
    });
    expect(fetchMock.mock.calls[2][0]).toBe('/api/v1/mind/reading/5');
    expect(fetchMock.mock.calls[2][1]?.method).toBe('PATCH');
    expect(JSON.parse(fetchMock.mock.calls[2][1]?.body as string)).toEqual({
      status: 'reading',
      progress_pct: 40,
    });
    expect(fetchMock.mock.calls[3][0]).toBe('/api/v1/mind/reading/5');
    expect(fetchMock.mock.calls[3][1]?.method).toBe('DELETE');
  });

  it('filters learning tracks and creates, patches and deletes them', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ tracks: [] }))
      .mockResolvedValueOnce(json({ id: 2, name: 'German', domain: 'language' }))
      .mockResolvedValueOnce(json({ id: 2, status: 'paused' }))
      .mockResolvedValueOnce(json({ ok: true }));
    const client = clientFor(fetchMock);

    expect(await client.listLearning({ domain: 'language', status: 'active' })).toEqual({
      tracks: [],
    });
    await client.createLearning({ name: 'German', domain: 'language', deck_id: 7 });
    await client.updateLearning(2, { status: 'paused' });
    await client.deleteLearning(2);

    const listUrl = new URL(fetchMock.mock.calls[0][0] as string, 'http://localhost');
    expect(listUrl.pathname).toBe('/api/v1/mind/learning');
    expect(Object.fromEntries(listUrl.searchParams)).toEqual({
      domain: 'language',
      status: 'active',
    });
    expect(JSON.parse(fetchMock.mock.calls[1][1]?.body as string)).toEqual({
      name: 'German',
      domain: 'language',
      deck_id: 7,
    });
    expect(fetchMock.mock.calls[2][0]).toBe('/api/v1/mind/learning/2');
    expect(fetchMock.mock.calls[2][1]?.method).toBe('PATCH');
    expect(fetchMock.mock.calls[3][0]).toBe('/api/v1/mind/learning/2');
    expect(fetchMock.mock.calls[3][1]?.method).toBe('DELETE');
  });
});

describe('Life OS life API', () => {
  function clientFor(fetchMock: ReturnType<typeof vi.fn>): ApiClient {
    return new ApiClient({
      baseUrl: '/api/v1',
      fetchImpl: fetchMock as unknown as typeof fetch,
    });
  }

  it('filters contacts, logs interactions and reads the birthday window', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ contacts: [] }))
      .mockResolvedValueOnce(json({ id: 4, name: 'Marta' }))
      .mockResolvedValueOnce(json({ interactions: [] }))
      .mockResolvedValueOnce(json({ id: 9, contact_id: 4, kind: 'call' }))
      .mockResolvedValueOnce(json({ birthdays: [] }));
    const client = clientFor(fetchMock);

    expect(await client.listContacts({ relation: 'family', q: 'Marta' })).toEqual({ contacts: [] });
    await client.createContact({ name: 'Marta', relation: 'family', contact_cadence_days: 30 });
    expect(await client.listContactInteractions(4)).toEqual({ interactions: [] });
    await client.createContactInteraction(4, {
      occurred_on: '2026-11-17',
      kind: 'call',
      note: 'Called about the gift',
    });
    expect(await client.listBirthdays(14)).toEqual({ birthdays: [] });

    const listUrl = new URL(fetchMock.mock.calls[0][0] as string, 'http://localhost');
    expect(listUrl.pathname).toBe('/api/v1/life/contacts');
    expect(Object.fromEntries(listUrl.searchParams)).toEqual({ relation: 'family', q: 'Marta' });
    expect(fetchMock.mock.calls[1][1]?.method).toBe('POST');
    expect(JSON.parse(fetchMock.mock.calls[1][1]?.body as string)).toEqual({
      name: 'Marta',
      relation: 'family',
      contact_cadence_days: 30,
    });
    expect(fetchMock.mock.calls[2][0]).toBe('/api/v1/life/contacts/4/interactions');
    expect(fetchMock.mock.calls[3][0]).toBe('/api/v1/life/contacts/4/interactions');
    expect(fetchMock.mock.calls[3][1]?.method).toBe('POST');
    expect(JSON.parse(fetchMock.mock.calls[3][1]?.body as string)).toEqual({
      occurred_on: '2026-11-17',
      kind: 'call',
      note: 'Called about the gift',
    });
    expect(fetchMock.mock.calls[4][0]).toBe('/api/v1/life/birthdays?days=14');
  });

  it('patches and deletes contacts', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ id: 4, last_contact_on: '2026-11-17' }))
      .mockResolvedValueOnce(json({ ok: true }));
    const client = clientFor(fetchMock);

    await client.updateContact(4, { last_contact_on: '2026-11-17' });
    await client.deleteContact(4);

    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/life/contacts/4');
    expect(fetchMock.mock.calls[0][1]?.method).toBe('PATCH');
    expect(JSON.parse(fetchMock.mock.calls[0][1]?.body as string)).toEqual({
      last_contact_on: '2026-11-17',
    });
    expect(fetchMock.mock.calls[1][0]).toBe('/api/v1/life/contacts/4');
    expect(fetchMock.mock.calls[1][1]?.method).toBe('DELETE');
  });

  it('filters documents, reads expiring ones and creates, patches and deletes them', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ documents: [] }))
      .mockResolvedValueOnce(json({ documents: [{ id: 3, days_away: 9 }] }))
      .mockResolvedValueOnce(json({ id: 3, title: 'Passport' }))
      .mockResolvedValueOnce(json({ id: 3, notes: 'Renewed' }))
      .mockResolvedValueOnce(json({ ok: true }));
    const client = clientFor(fetchMock);

    expect(await client.listDocuments({ kind: 'passport' })).toEqual({ documents: [] });
    expect((await client.listExpiringDocuments(14)).documents[0].days_away).toBe(9);
    await client.createDocument({
      kind: 'passport',
      title: 'Passport',
      expires_on: '2026-11-26',
      file_path: 'Docs/passport.pdf',
    });
    await client.updateDocument(3, { notes: 'Renewed' });
    await client.deleteDocument(3);

    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/life/documents?kind=passport');
    expect(fetchMock.mock.calls[1][0]).toBe('/api/v1/life/documents/expiring?days=14');
    expect(fetchMock.mock.calls[2][1]?.method).toBe('POST');
    expect(JSON.parse(fetchMock.mock.calls[2][1]?.body as string)).toEqual({
      kind: 'passport',
      title: 'Passport',
      expires_on: '2026-11-26',
      file_path: 'Docs/passport.pdf',
    });
    expect(fetchMock.mock.calls[3][0]).toBe('/api/v1/life/documents/3');
    expect(fetchMock.mock.calls[3][1]?.method).toBe('PATCH');
    expect(fetchMock.mock.calls[4][0]).toBe('/api/v1/life/documents/3');
    expect(fetchMock.mock.calls[4][1]?.method).toBe('DELETE');
  });

  it('filters inventory and posts prices as integer minor units', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ items: [] }))
      .mockResolvedValueOnce(json({ id: 7, name: 'Laptop' }))
      .mockResolvedValueOnce(json({ id: 7, location: 'Shelf' }))
      .mockResolvedValueOnce(json({ ok: true }));
    const client = clientFor(fetchMock);

    expect(await client.listInventory({ category: 'electronics', q: 'laptop' })).toEqual({ items: [] });
    await client.createInventoryItem({
      name: 'Laptop',
      category: 'electronics',
      price_minor: 24_999_00,
      currency: 'CZK',
      warranty_until: '2028-01-01',
    });
    await client.updateInventoryItem(7, { location: 'Shelf' });
    await client.deleteInventoryItem(7);

    const listUrl = new URL(fetchMock.mock.calls[0][0] as string, 'http://localhost');
    expect(listUrl.pathname).toBe('/api/v1/life/inventory');
    expect(Object.fromEntries(listUrl.searchParams)).toEqual({ category: 'electronics', q: 'laptop' });
    expect(JSON.parse(fetchMock.mock.calls[1][1]?.body as string)).toEqual({
      name: 'Laptop',
      category: 'electronics',
      price_minor: 2_499_900,
      currency: 'CZK',
      warranty_until: '2028-01-01',
    });
    expect(fetchMock.mock.calls[2][0]).toBe('/api/v1/life/inventory/7');
    expect(fetchMock.mock.calls[2][1]?.method).toBe('PATCH');
    expect(fetchMock.mock.calls[3][0]).toBe('/api/v1/life/inventory/7');
    expect(fetchMock.mock.calls[3][1]?.method).toBe('DELETE');
  });

  it('filters maintenance, reads due rules, marks done and deletes', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ rules: [] }))
      .mockResolvedValueOnce(json({ rules: [{ id: 2, days_away: 5 }] }))
      .mockResolvedValueOnce(json({ id: 2, title: 'Oil change' }))
      .mockResolvedValueOnce(json({ id: 2, last_done_on: '2026-11-17', next_due_on: '2027-05-17' }))
      .mockResolvedValueOnce(json({ ok: true }));
    const client = clientFor(fetchMock);

    expect(await client.listMaintenance({ target_type: 'vehicle', status: 'active' })).toEqual({
      rules: [],
    });
    expect((await client.listDueMaintenance(14)).rules[0].days_away).toBe(5);
    await client.createMaintenanceRule({
      target_type: 'vehicle',
      target_id: 7,
      title: 'Oil change',
      interval_days: 180,
      enabled: true,
    });
    const done = await client.updateMaintenanceRule(2, { last_done_on: '2026-11-17' });
    await client.deleteMaintenanceRule(2);

    const listUrl = new URL(fetchMock.mock.calls[0][0] as string, 'http://localhost');
    expect(listUrl.pathname).toBe('/api/v1/life/maintenance');
    expect(Object.fromEntries(listUrl.searchParams)).toEqual({
      target_type: 'vehicle',
      status: 'active',
    });
    expect(fetchMock.mock.calls[1][0]).toBe('/api/v1/life/maintenance/due?days=14');
    expect(fetchMock.mock.calls[2][1]?.method).toBe('POST');
    expect(JSON.parse(fetchMock.mock.calls[2][1]?.body as string)).toEqual({
      target_type: 'vehicle',
      target_id: 7,
      title: 'Oil change',
      interval_days: 180,
      enabled: true,
    });
    expect(fetchMock.mock.calls[3][0]).toBe('/api/v1/life/maintenance/2');
    expect(fetchMock.mock.calls[3][1]?.method).toBe('PATCH');
    expect(done.next_due_on).toBe('2027-05-17');
    expect(fetchMock.mock.calls[4][0]).toBe('/api/v1/life/maintenance/2');
    expect(fetchMock.mock.calls[4][1]?.method).toBe('DELETE');
  });
});

describe('System sources API', () => {
  function clientFor(fetchMock: ReturnType<typeof vi.fn>): ApiClient {
    return new ApiClient({
      baseUrl: '/api/v1',
      fetchImpl: fetchMock as unknown as typeof fetch,
    });
  }

  it('lists sources from /system/sources', async () => {
    const payload = {
      sources: [
        {
          id: 3,
          kind: 'ics',
          name: 'Google Calendar (ICS)',
          enabled: true,
          status: 'ok',
          last_sync_at: '2026-11-17T09:00:00Z',
          last_error: null,
          config_hint: 'OS_CALENDAR_ICS_URL, OS_CALENDAR_ICS_PATH',
          manual_fallback: 'exported .ics',
        },
      ],
    };
    const fetchMock = vi.fn().mockResolvedValue(json(payload));
    const client = clientFor(fetchMock);

    expect(await client.listSources()).toEqual(payload);
    expect(fetchMock).toHaveBeenCalledOnce();
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/system/sources');
    expect(fetchMock.mock.calls[0][1]?.method).toBe('GET');
  });

  it('patches only the enabled flag on the kill switch', async () => {
    const updated = {
      id: 3,
      kind: 'ics',
      name: 'Google Calendar (ICS)',
      enabled: false,
      status: 'disabled',
      last_sync_at: '2026-11-17T09:00:00Z',
      last_error: null,
      config_hint: 'OS_CALENDAR_ICS_URL',
      manual_fallback: 'exported .ics',
    };
    const fetchMock = vi.fn().mockResolvedValue(json(updated));
    const client = clientFor(fetchMock);

    expect(await client.updateSource(3, { enabled: false })).toEqual(updated);
    expect(fetchMock).toHaveBeenCalledOnce();
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/system/sources/3');
    expect(fetchMock.mock.calls[0][1]?.method).toBe('PATCH');
    expect(JSON.parse(fetchMock.mock.calls[0][1]?.body as string)).toEqual({ enabled: false });
    expect((fetchMock.mock.calls[0][1]?.headers as Headers).get('content-type')).toBe(
      'application/json',
    );
  });

  it('posts a sync request and returns message plus counters', async () => {
    const result = {
      id: 3,
      name: 'Google Calendar (ICS)',
      status: 'ok',
      last_sync_at: '2026-11-17T11:00:00Z',
      message: 'Synced 3 events.',
      counters: { added: 2, updated: 1 },
    };
    const fetchMock = vi.fn().mockResolvedValue(json(result));
    const client = clientFor(fetchMock);

    expect(await client.syncSource(3)).toEqual(result);
    expect(fetchMock).toHaveBeenCalledOnce();
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/system/sources/3/sync');
    expect(fetchMock.mock.calls[0][1]?.method).toBe('POST');
    expect(JSON.parse(fetchMock.mock.calls[0][1]?.body as string)).toEqual({});
    expect(fetchMock.mock.calls[0][1]?.signal).toBeInstanceOf(AbortSignal);
  });

  it('exposes a disabled-source sync rejection as a 409 with code source_disabled', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      json(
        { error: { code: 'source_disabled', message: 'Source is disabled' } },
        409,
      ),
    );
    const client = clientFor(fetchMock);

    const error = await client.syncSource('google-ics').catch((reason: unknown) => reason);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 409, code: 'source_disabled' });
    expect(fetchMock).toHaveBeenCalledOnce();
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/system/sources/google-ics/sync');
    expect(fetchMock.mock.calls[0][1]?.method).toBe('POST');
  });
});

describe('Daily plan suggestion API', () => {
  function clientFor(fetchMock: ReturnType<typeof vi.fn>): ApiClient {
    return new ApiClient({
      baseUrl: '/api/v1',
      fetchImpl: fetchMock as unknown as typeof fetch,
    });
  }

  it('requests /time/plan/suggest with the given date and returns the payload', async () => {
    const payload = {
      date: '2026-11-20',
      slots: [{ start_at: '2026-11-20T08:00:00Z', end_at: '2026-11-20T10:00:00Z', minutes: 120 }],
      suggestions: [
        {
          commitment_id: 7,
          title: 'Write report',
          estimate_minutes: 60,
          due_date: '2026-11-20',
          priority_score: 16,
          slot: { start_at: '2026-11-20T08:00:00Z', end_at: '2026-11-20T09:00:00Z', minutes: 60 },
          reason: 'due today',
        },
      ],
    };
    const fetchMock = vi.fn().mockResolvedValue(json(payload));
    expect(await clientFor(fetchMock).suggestPlan('2026-11-20')).toEqual(payload);
    const url = new URL(fetchMock.mock.calls[0][0] as string, 'http://localhost');
    expect(url.pathname).toBe('/api/v1/time/plan/suggest');
    expect(url.searchParams.get('date')).toBe('2026-11-20');
    expect(fetchMock.mock.calls[0][1]?.method).toBe('GET');
  });
});

describe('System search API', () => {
  function clientFor(fetchMock: ReturnType<typeof vi.fn>): ApiClient {
    return new ApiClient({
      baseUrl: '/api/v1',
      fetchImpl: fetchMock as unknown as typeof fetch,
    });
  }

  it('searches /system/search with q and the default limit of 50', async () => {
    const payload = {
      query: 'naucit se',
      results: [
        {
          entity_type: 'commitment',
          entity_id: 7,
          title: 'Naučit se FTS',
          body: 'Pátý týden',
        },
      ],
    };
    const fetchMock = vi.fn().mockResolvedValue(json(payload));
    const client = clientFor(fetchMock);

    expect(await client.search('naucit se')).toEqual(payload);
    expect(fetchMock).toHaveBeenCalledOnce();
    const url = new URL(fetchMock.mock.calls[0][0] as string, 'http://localhost');
    expect(url.pathname).toBe('/api/v1/system/search');
    expect(url.searchParams.get('q')).toBe('naucit se');
    expect(url.searchParams.get('limit')).toBe('50');
    expect(fetchMock.mock.calls[0][1]?.method).toBe('GET');
  });

  it('passes an explicit limit through to the search endpoint', async () => {
    const payload = { query: 'x', results: [] };
    const fetchMock = vi.fn().mockResolvedValue(json(payload));
    const client = clientFor(fetchMock);

    expect(await client.search('x', 10)).toEqual(payload);
    const url = new URL(fetchMock.mock.calls[0][0] as string, 'http://localhost');
    expect(url.searchParams.get('q')).toBe('x');
    expect(url.searchParams.get('limit')).toBe('10');
  });
});

describe('Life OS weekly review API', () => {
  it('requests /review/weekly with the chosen week as a query param', async () => {
    const payload = {
      week_start: '2026-11-16',
      week_end: '2026-11-22',
      goals: [],
      projects: [],
      what_got_done: [],
      habit_adherence: { from: '2026-11-16', to: '2026-11-22', habits: [] },
      stale_projects: [],
      study: { items: [] },
      journal_days: { error: 'journal disabled' },
      satisfaction: { status: 'prompt', prompt: 'How satisfied are you with this week?' },
    };
    const fetchMock = vi.fn().mockResolvedValue(json(payload));
    const client = new ApiClient({
      baseUrl: '/api/v1',
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    expect(await client.getWeeklyReview('2026-11-16')).toEqual(payload);
    expect(fetchMock).toHaveBeenCalledOnce();
    const url = new URL(fetchMock.mock.calls[0][0] as string, 'http://localhost');
    expect(url.pathname).toBe('/api/v1/review/weekly');
    expect(url.searchParams.get('week')).toBe('2026-11-16');
    expect(fetchMock.mock.calls[0][1]?.method).toBe('GET');
  });

  it('omits the week param when no week is supplied', async () => {
    const fetchMock = vi.fn().mockResolvedValue(json({ week_start: '2026-11-16' }));
    const client = new ApiClient({
      baseUrl: '/api/v1',
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    await client.getWeeklyReview();

    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/review/weekly');
  });
});
