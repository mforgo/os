import type {
  ApkgImportResult,
  Attachment,
  AttachmentList,
  AuthStatus,
  Card,
  CardPage,
  CardTagList,
  DayPlan,
  Deck,
  DeckPage,
  ExportCreated,
  ExportEntry,
  ExportList,
  Health,
  ImportJob,
  ImportJobList,
  JobDetail,
  JobList,
  JobRunResult,
  MintedCard,
  Readiness,
  RecodexStatus,
  RecodexSyncResult,
  Review,
  ReviewPage,
  ReviewResult,
  RuntimeConfig,
  ScholarshipRequest,
  UndoResult,
  ScholarshipResult,
  SessionPlan,
  SisGrade,
  SisGradePage,
  SisImportResult,
  SkillNode,
  SkillTree,
} from './types';

export const UNAUTHORIZED_EVENT = 'academic:unauthorized';

export type QueryValue = string | number | boolean | null | undefined;

export interface ApiClientOptions {
  baseUrl?: string;
  fetchImpl?: typeof fetch;
  timeoutMs?: number;
}

interface RequestOptions {
  query?: Record<string, QueryValue>;
  body?: unknown;
  timeoutMs?: number;
  retries?: number;
  signal?: AbortSignal;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;

  constructor(message: string, status = 0, code = 'network_error', details?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

function buildQuery(query?: Record<string, QueryValue>): string {
  if (!query) return '';
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== null && value !== undefined && value !== '') {
      params.set(key, String(value));
    }
  }
  const encoded = params.toString();
  return encoded ? `?${encoded}` : '';
}

/** Comma-joins tag names for the query string; a name may itself contain spaces. */
function tagParam(value?: string | string[]): string | undefined {
  if (value === undefined) return undefined;
  return Array.isArray(value) ? value.join(',') : value;
}

function isJsonBody(body: unknown): body is Record<string, unknown> | unknown[] {
  return (
    body !== null &&
    typeof body === 'object' &&
    !(body instanceof FormData) &&
    !(body instanceof Blob) &&
    !(body instanceof ArrayBuffer)
  );
}

function filenameFromDisposition(header: string | null, fallback: string): string {
  if (!header) return fallback;
  const utf8 = /filename\*=UTF-8''([^;]+)/i.exec(header);
  if (utf8?.[1]) return decodeURIComponent(utf8[1]);
  const basic = /filename="?([^";]+)"?/i.exec(header);
  return basic?.[1] ?? fallback;
}

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

export class ApiClient {
  private readonly baseUrl: string;
  private readonly fetchImpl: typeof fetch;
  private readonly timeoutMs: number;

  constructor(options: ApiClientOptions = {}) {
    this.baseUrl = (options.baseUrl ?? '/api/v1').replace(/\/$/, '');
    this.fetchImpl = options.fetchImpl ?? globalThis.fetch.bind(globalThis);
    this.timeoutMs = options.timeoutMs ?? 20_000;
  }

  private notifyUnauthorized(): void {
    if (typeof window !== 'undefined') {
      window.dispatchEvent(new CustomEvent(UNAUTHORIZED_EVENT));
    }
  }

  private async errorFrom(response: Response): Promise<ApiError> {
    let message = `Request failed (${response.status})`;
    let code = 'http_error';
    let details: unknown;
    const contentType = response.headers.get('content-type') ?? '';
    try {
      if (contentType.includes('application/json')) {
        const payload = (await response.json()) as {
          error?: { code?: string; message?: string };
        };
        details = payload;
        if (payload.error?.message) message = payload.error.message;
        if (payload.error?.code) code = payload.error.code;
      } else {
        const text = await response.text();
        if (text.trim()) message = text.trim().slice(0, 300);
      }
    } catch {
      // Keep the status-based fallback when the error body is malformed.
    }
    if (response.status === 401) {
      this.notifyUnauthorized();
    }
    return new ApiError(message, response.status, code, details);
  }

  private async request<T>(
    method: string,
    path: string,
    options: RequestOptions = {},
  ): Promise<T> {
    const url = `${this.baseUrl}${path}${buildQuery(options.query)}`;
    const maxRetries = options.retries ?? (method === 'GET' ? 2 : 0);
    let lastError: ApiError | null = null;

    for (let attempt = 0; attempt <= maxRetries; attempt += 1) {
      const controller = new AbortController();
      const timeout = setTimeout(
        () => controller.abort(),
        options.timeoutMs ?? this.timeoutMs,
      );
      const onAbort = () => controller.abort();
      options.signal?.addEventListener('abort', onAbort, { once: true });

      try {
        const headers = new Headers({ Accept: 'application/json' });
        let body: BodyInit | undefined;
        if (options.body !== undefined) {
          if (isJsonBody(options.body)) {
            headers.set('Content-Type', 'application/json');
            body = JSON.stringify(options.body);
          } else {
            body = options.body as BodyInit;
          }
        }

        const response = await this.fetchImpl(url, {
          method,
          credentials: 'same-origin',
          headers,
          body,
          signal: controller.signal,
        });

        if (!response.ok) {
          const error = await this.errorFrom(response);
          if (response.status >= 500 && attempt < maxRetries) {
            lastError = error;
            await sleep(250 * 2 ** attempt);
            continue;
          }
          throw error;
        }

        if (response.status === 204) return undefined as T;
        const contentType = response.headers.get('content-type') ?? '';
        if (contentType.includes('application/json')) {
          return (await response.json()) as T;
        }
        return (await response.text()) as T;
      } catch (error) {
        if (error instanceof ApiError) {
          if (error.status === 0 && attempt < maxRetries) {
            lastError = error;
            await sleep(250 * 2 ** attempt);
            continue;
          }
          throw error;
        }
        const aborted = error instanceof Error && error.name === 'AbortError';
        const wrapped = new ApiError(
          aborted ? 'The request timed out. Please try again.' : 'Could not reach the API.',
          0,
          aborted ? 'timeout' : 'network_error',
          error,
        );
        if (attempt < maxRetries) {
          lastError = wrapped;
          await sleep(250 * 2 ** attempt);
          continue;
        }
        throw wrapped;
      } finally {
        clearTimeout(timeout);
        options.signal?.removeEventListener('abort', onAbort);
      }
    }

    throw lastError ?? new ApiError('Request failed.');
  }

  private get<T>(path: string, query?: Record<string, QueryValue>): Promise<T> {
    return this.request<T>('GET', path, { query });
  }

  private post<T>(path: string, body?: unknown, options: RequestOptions = {}): Promise<T> {
    return this.request<T>('POST', path, { ...options, body });
  }

  private patch<T>(path: string, body: unknown): Promise<T> {
    return this.request<T>('PATCH', path, { body });
  }

  private delete(path: string): Promise<void> {
    return this.request<void>('DELETE', path);
  }

  // -- auth ---------------------------------------------------------------

  authStatus(): Promise<AuthStatus> {
    return this.get<AuthStatus>('/auth/status');
  }

  login(pin?: string, totp?: string): Promise<AuthStatus> {
    const body: Record<string, string> = {};
    if (pin) body.pin = pin;
    if (totp) body.totp = totp;
    return this.post<AuthStatus>('/auth/login', body);
  }

  logout(): Promise<AuthStatus> {
    return this.post<AuthStatus>('/auth/logout');
  }

  // -- decks/cards --------------------------------------------------------

  listDecks(limit = 50, cursor?: string | null): Promise<DeckPage> {
    return this.get<DeckPage>('/decks', { limit, cursor });
  }

  async listAllDecks(): Promise<Deck[]> {
    const decks: Deck[] = [];
    let cursor: string | null = null;
    for (let page = 0; page < 100; page += 1) {
      const result = await this.listDecks(1000, cursor);
      decks.push(...result.decks);
      cursor = result.next_cursor;
      if (!cursor) break;
    }
    return decks;
  }

  createDeck(name: string): Promise<Deck> {
    return this.post<Deck>('/decks', { name });
  }

  updateDeck(id: number, name: string): Promise<Deck> {
    return this.patch<Deck>(`/decks/${id}`, { name });
  }

  deleteDeck(id: number): Promise<void> {
    return this.delete(`/decks/${id}`);
  }

  listCards(options: {
    limit?: number;
    cursor?: string | null;
    deckId?: number | null;
  } = {}): Promise<CardPage> {
    return this.get<CardPage>('/cards', {
      limit: options.limit ?? 50,
      cursor: options.cursor,
      deck_id: options.deckId,
    });
  }

  /** Distinct note tags (with counts) available for a session tag menu. */
  listCardTags(deckId?: number | null): Promise<CardTagList> {
    return this.get<CardTagList>('/cards/tags', { deck_id: deckId });
  }

  async listAllCards(deckId?: number | null): Promise<Card[]> {
    const cards: Card[] = [];
    let cursor: string | null = null;
    for (let page = 0; page < 100; page += 1) {
      const result = await this.listCards({ limit: 1000, cursor, deckId });
      cards.push(...result.cards);
      cursor = result.next_cursor;
      if (!cursor) break;
    }
    return cards;
  }

  getCard(id: number): Promise<Card> {
    return this.get<Card>(`/cards/${id}`);
  }

  createCard(input: {
    deck_id: number;
    flds: string;
    sfld?: string;
    tags?: string;
    due?: number | null;
  }): Promise<Card> {
    return this.post<Card>('/cards', input);
  }

  updateCard(
    id: number,
    input: Partial<Pick<Card, 'deck_id' | 'ord' | 'due' | 'flds' | 'sfld' | 'tags'>>,
  ): Promise<Card> {
    return this.patch<Card>(`/cards/${id}`, input);
  }

  deleteCard(id: number): Promise<void> {
    return this.delete(`/cards/${id}`);
  }

  // -- review/session -----------------------------------------------------

  listReviews(options: {
    limit?: number;
    cursor?: string | null;
    cardId?: number | null;
    deckId?: number | null;
    startDate?: string | number | null;
    endDate?: string | number | null;
  } = {}): Promise<ReviewPage> {
    return this.get<ReviewPage>('/reviews', {
      limit: options.limit ?? 50,
      cursor: options.cursor,
      card_id: options.cardId,
      deck_id: options.deckId,
      start_date: options.startDate,
      end_date: options.endDate,
    });
  }

  async listAllReviews(options: {
    deckId?: number | null;
    startDate?: string | number | null;
    endDate?: string | number | null;
    maxReviews?: number;
  } = {}): Promise<Review[]> {
    const max = options.maxReviews ?? 10_000;
    const reviews: Review[] = [];
    let cursor: string | null = null;
    for (let page = 0; page < 100 && reviews.length < max; page += 1) {
      const result = await this.listReviews({
        limit: Math.min(1000, max - reviews.length),
        cursor,
        deckId: options.deckId,
        startDate: options.startDate,
        endDate: options.endDate,
      });
      reviews.push(...result.reviews);
      cursor = result.next_cursor;
      if (!cursor) break;
    }
    return reviews;
  }

  submitReview(
    cardId: number,
    rating: number,
    durationMs: number,
    extra: { revealMs?: number; rateMs?: number; sessionPos?: number; sessionId?: string; confidence?: number } = {},
  ): Promise<ReviewResult> {
    return this.post<ReviewResult>(`/cards/${cardId}/review`, {
      rating,
      duration_ms: Math.max(0, Math.round(durationMs)),
      reveal_ms: extra.revealMs == null ? undefined : Math.max(0, Math.round(extra.revealMs)),
      rate_ms: extra.rateMs == null ? undefined : Math.max(0, Math.round(extra.rateMs)),
      session_pos: extra.sessionPos,
      session_id: extra.sessionId,
      confidence: extra.confidence,
    });
  }

  undoReview(reviewId: number): Promise<UndoResult> {
    return this.post<UndoResult>(`/reviews/${reviewId}/undo`, {});
  }

  createSession(input: {
    deck_id?: number | null;
    max_cards?: number;
    easy_day_factor?: number;
    cooldown_seconds?: number;
    sibling_key?: string | null;
    tags?: string | string[];
    tagMatch?: 'all' | 'any';
  }): Promise<SessionPlan> {
    const { tagMatch, ...rest } = input;
    return this.post<SessionPlan>('/scheduler/session', {
      ...rest,
      tag_match: tagMatch,
    });
  }

  getSession(sessionId: string): Promise<SessionPlan> {
    return this.get<SessionPlan>(`/scheduler/session/${encodeURIComponent(sessionId)}`);
  }

  /** Read-only proposal: review backlog vs. next gate-critical skill problem. */
  getDayPlan(
    options: {
      maxCards?: number;
      maxSolve?: number;
      deckId?: number | null;
      tags?: string | string[];
      tagMatch?: 'all' | 'any';
    } = {},
  ): Promise<DayPlan> {
    return this.get<DayPlan>('/scheduler/plan', {
      max_cards: options.maxCards,
      max_solve: options.maxSolve,
      deck_id: options.deckId,
      tags: tagParam(options.tags),
      tag_match: options.tagMatch,
    });
  }

  /** Read-only full skill tree with derived statuses and gate progress. */
  getSkillTree(): Promise<SkillTree> {
    return this.get<SkillTree>('/skills');
  }

  /** Read-only detail for one skill node, in the same shape as the tree. */
  getSkillNode(nodeId: string): Promise<SkillNode> {
    return this.get<SkillNode>(`/skills/${encodeURIComponent(nodeId)}`);
  }

  /** One-way tree→deck mint; repeated calls return the existing card. */
  mintSkillCard(
    problemId: string,
    input: {
      deck_id?: number | null;
      deck_name?: string;
      front?: string;
      back?: string;
      tags?: string;
    } = {},
  ): Promise<MintedCard> {
    return this.post<MintedCard>(
      `/skills/progress/${encodeURIComponent(problemId)}/mint`,
      input,
    );
  }

  // -- imports/attachments ------------------------------------------------

  importApkg(file: File): Promise<ApkgImportResult> {
    const form = new FormData();
    form.append('file', file);
    return this.request<ApkgImportResult>('POST', '/import/apkg', {
      body: form,
      timeoutMs: 310_000,
      retries: 0,
    });
  }

  importJob(jobId: string): Promise<ImportJob> {
    return this.get<ImportJob>(`/import/${encodeURIComponent(jobId)}`);
  }

  listImports(limit = 20): Promise<ImportJobList> {
    return this.get<ImportJobList>('/imports', { limit });
  }

  listAttachments(): Promise<AttachmentList> {
    return this.get<AttachmentList>('/attachments');
  }

  uploadAttachment(file: File): Promise<Attachment> {
    const form = new FormData();
    form.append('file', file);
    return this.request<Attachment>('POST', '/attachments', {
      body: form,
      timeoutMs: 120_000,
      retries: 0,
    });
  }

  attachmentUrl(name: string): string {
    return `${this.baseUrl}/attachments/${encodeURIComponent(name)}`;
  }

  // -- exports ------------------------------------------------------------

  listExports(): Promise<ExportList> {
    return this.get<ExportList>('/export');
  }

  createExport(scopes: string[]): Promise<ExportCreated> {
    return this.post<ExportCreated>('/export', { scopes }, { timeoutMs: 180_000 });
  }

  async downloadExport(exportId: string): Promise<{ blob: Blob; filename: string }> {
    const response = await this.fetchImpl(
      `${this.baseUrl}/export/${encodeURIComponent(exportId)}`,
      { credentials: 'same-origin' },
    );
    if (!response.ok) throw await this.errorFrom(response);
    return {
      blob: await response.blob(),
      filename: filenameFromDisposition(
        response.headers.get('content-disposition'),
        `${exportId}.tar.zst`,
      ),
    };
  }

  // -- MFF ----------------------------------------------------------------

  recodexStatus(): Promise<RecodexStatus> {
    return this.get<RecodexStatus>('/mff/recodex');
  }

  syncRecodex(instanceIds: string[] | null = null): Promise<RecodexSyncResult> {
    return this.post<RecodexSyncResult>(
      '/mff/recodex',
      instanceIds ? { instance_ids: instanceIds } : {},
      { timeoutMs: 120_000 },
    );
  }

  listSisGrades(options: {
    limit?: number;
    cursor?: string | null;
    semester?: string | null;
    courseCode?: string | null;
  } = {}): Promise<SisGradePage> {
    return this.get<SisGradePage>('/mff/sis', {
      limit: options.limit ?? 50,
      cursor: options.cursor,
      semester: options.semester,
      course_code: options.courseCode,
    });
  }

  async listAllSisGrades(): Promise<SisGrade[]> {
    const grades: SisGrade[] = [];
    let cursor: string | null = null;
    for (let page = 0; page < 100; page += 1) {
      const result = await this.listSisGrades({ limit: 1000, cursor });
      grades.push(...result.grades);
      cursor = result.next_cursor;
      if (!cursor) break;
    }
    return grades;
  }

  importSis(file: File): Promise<SisImportResult> {
    const form = new FormData();
    form.append('file', file);
    return this.request<SisImportResult>('POST', '/mff/sis', {
      body: form,
      timeoutMs: 60_000,
      retries: 0,
    });
  }

  computeScholarship(input: ScholarshipRequest): Promise<ScholarshipResult> {
    return this.post<ScholarshipResult>('/scholarship', input);
  }

  // -- admin --------------------------------------------------------------

  health(): Promise<Health> {
    return this.get<Health>('/admin/health');
  }

  readiness(): Promise<Readiness> {
    return this.get<Readiness>('/admin/health/ready');
  }

  runtimeConfig(): Promise<RuntimeConfig> {
    return this.get<RuntimeConfig>('/admin/config');
  }

  listJobs(): Promise<JobList> {
    return this.get<JobList>('/admin/jobs');
  }

  getJob(name: string): Promise<JobDetail> {
    return this.get<JobDetail>(`/admin/jobs/${encodeURIComponent(name)}`);
  }

  runJob(name: string): Promise<JobRunResult> {
    return this.post<JobRunResult>(`/admin/jobs/${encodeURIComponent(name)}/run`, {}, {
      timeoutMs: 120_000,
    });
  }
}

export const api = new ApiClient();

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError;
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return 'Something went wrong.';
}

export function exportEntries(list: ExportList): ExportEntry[] {
  return [...list.exports].sort((a, b) =>
    b.manifest.created_at.localeCompare(a.manifest.created_at),
  );
}
