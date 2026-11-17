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
