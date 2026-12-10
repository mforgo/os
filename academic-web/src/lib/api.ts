import type {
  AgendaPayload,
  ApkgImportResult,
  Area,
  Attachment,
  AttachmentList,
  AuthStatus,
  BirthdayAlert,
  BoardView,
  BodyFood,
  BodyMeal,
  BodyMeasurement,
  BodyMeasurementBulkResult,
  BodyMeasurementInput,
  BodyNutritionEntry,
  BodyNutritionInput,
  BodySummary,
  BodySummaryPeriod,
  BodyWorkout,
  BodyWorkoutInput,
  CalendarEvent,
  CalendarEventInput,
  CalendarSyncResult,
  CalendarView,
  Card,
  CardPage,
  CardTagList,
  Commitment,
  CommitmentLog,
  CommitmentPage,
  Contact,
  ContactInput,
  DayPlan,
  Deck,
  DeckPage,
  Document,
  DocumentInput,
  DueMaintenanceRule,
  EgoChannel,
  EgoChatResult,
  EgoMessageList,
  EgoNudgeList,
  EgoNudgeResult,
  EgoScanResult,
  EgoStatus,
  EgoTelegramTestResult,
  ExpiringDocument,
  ExportCreated,
  ExportEntry,
  ExportList,
  FreeSlot,
  Goal,
  HabitAdherenceReport,
  Health,
  ImportJob,
  ImportJobList,
  IntegrationSource,
  IntegrationSourceInput,
  Interaction,
  InteractionInput,
  InventoryItem,
  InventoryItemInput,
  JobDetail,
  JobList,
  JobRunResult,
  JournalDetail,
  JournalEntry,
  JournalReindexResult,
  LearningDomain,
  LearningStatus,
  LearningTrack,
  LearningTrackInput,
  MaintenanceRule,
  MaintenanceRuleInput,
  MintedCard,
  ModuleToggle,
  MoneyAccount,
  MoneyAccountInput,
  MoneyBalance,
  MoneyBalanceInput,
  MoneyBudget,
  MoneyBudgetInput,
  MoneyCategory,
  MoneyCategoryInput,
  MoneyImportBatch,
  MoneyImportProfile,
  MoneyInsights,
  MoneyNetWorth,
  MoneyOverview,
  MoneyRecurring,
  MoneyRule,
  MoneyTransaction,
  MoneyTransactionInput,
  OwlOverview,
  OwlSyncResult,
  PlanSuggestionResponse,
  Project,
  Readiness,
  ReadingItem,
  ReadingItemInput,
  ReadingKind,
  ReadingStatus,
  RecodexStatus,
  RecodexSyncResult,
  Review,
  ReviewPage,
  ReviewResult,
  RuntimeConfig,
  ScholarshipRequest,
  ScholarshipResult,
  SearchResponse,
  SessionPlan,
  SisGrade,
  SisGradePage,
  SisImportResult,
  SkillCheckpointInput,
  SkillNode,
  SkillTree,
  SourceSyncResult,
  StudyEntry,
  StudyEntryInput,
  StudyItem,
  StudyOverview,
  StudyRefreshResult,
  StudyRequirementInput,
  StudyRequirementsResult,
  SummaryGroup,
  Tag,
  TimeCalendar,
  TimeEntry,
  TimeEntryInput,
  TimeSummary,
  TodayPayload,
  UndoResult,
  WeeklyReview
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

  private put<T>(path: string, body: unknown): Promise<T> {
    return this.request<T>('PUT', path, { body });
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

  owlOverview(): Promise<OwlOverview> {
    return this.get<OwlOverview>('/mff/owl');
  }

  syncOwl(): Promise<OwlSyncResult> {
    return this.post<OwlSyncResult>('/mff/owl', {}, { timeoutMs: 180_000 });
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

  // -- study --------------------------------------------------------------

  getStudy(): Promise<StudyOverview> {
    return this.get<StudyOverview>('/study');
  }

  refreshStudy(): Promise<StudyRefreshResult> {
    return this.post<StudyRefreshResult>('/study/refresh', {}, { timeoutMs: 120_000 });
  }

  addStudyEntry(courseId: number, body: StudyEntryInput): Promise<StudyEntry> {
    return this.post<StudyEntry>(`/study/courses/${courseId}/entries`, body);
  }

  deleteStudyEntry(id: number): Promise<void> {
    return this.delete(`/study/entries/${id}`);
  }

  updateStudyRequirements(
    courseId: number,
    requirements: StudyRequirementInput[],
  ): Promise<StudyRequirementsResult> {
    return this.put<StudyRequirementsResult>(`/study/courses/${courseId}/requirements`, {
      requirements,
    });
  }

  // -- skills (design/09 §8) ---------------------------------------------

  markProblemSolved(
    problemId: string,
    options: { evidence?: string; solvedAt?: string | null } = {},
  ): Promise<SkillNode> {
    return this.post<SkillNode>('/skills/progress', {
      problem_id: problemId,
      evidence: options.evidence ?? '',
      solved_at: options.solvedAt ?? null,
    });
  }

  unmarkProblemSolved(problemId: string): Promise<void> {
    return this.delete(`/skills/progress/${encodeURIComponent(problemId)}`);
  }

  recordSkillCheckpoint(
    nodeId: string,
    input: SkillCheckpointInput,
  ): Promise<SkillNode> {
    return this.post<SkillNode>(
      `/skills/checkpoints/${encodeURIComponent(nodeId)}`,
      input,
    );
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

  // -- System: integration sources ------------------------------------------

  listSources(): Promise<{ sources: IntegrationSource[] }> {
    return this.get<{ sources: IntegrationSource[] }>('/system/sources');
  }

  updateSource(
    id: number | string,
    input: IntegrationSourceInput,
  ): Promise<IntegrationSource> {
    return this.patch<IntegrationSource>(`/system/sources/${encodeURIComponent(id)}`, input);
  }

  syncSource(id: number | string): Promise<SourceSyncResult> {
    return this.post<SourceSyncResult>(
      `/system/sources/${encodeURIComponent(id)}/sync`,
      {},
      { timeoutMs: 120_000 },
    );
  }

  // -- System: search --------------------------------------------------------

  /** Diacritic-insensitive full-text search over indexed captured items. */
  search(q: string, limit = 50): Promise<SearchResponse> {
    return this.get<SearchResponse>('/system/search', { q, limit });
  }

  // -- Life OS: Today / weekly review ---------------------------------------

  getToday(date?: string): Promise<TodayPayload> {
    return this.get<TodayPayload>('/today', { date });
  }

  getWeeklyReview(week?: string): Promise<WeeklyReview> {
    return this.get<WeeklyReview>('/review/weekly', { week });
  }

  // -- Life OS: Plan --------------------------------------------------------

  listAreas(): Promise<{ areas: Area[] }> {
    return this.get<{ areas: Area[] }>('/plan/areas');
  }

  createArea(input: { name: string; kind?: string; color?: string | null }): Promise<Area> {
    return this.post<Area>('/plan/areas', input);
  }

  listGoals(areaId?: number): Promise<{ goals: Goal[] }> {
    return this.get<{ goals: Goal[] }>('/plan/goals', { area_id: areaId });
  }

  createGoal(input: { title: string; area_id?: number; horizon?: string; target_date?: string }): Promise<Goal> {
    return this.post<Goal>('/plan/goals', input);
  }

  updateGoal(id: number, input: Record<string, unknown>): Promise<Goal> {
    return this.patch<Goal>(`/plan/goals/${id}`, input);
  }

  deleteGoal(id: number): Promise<void> {
    return this.delete(`/plan/goals/${id}`);
  }

  listProjects(areaId?: number, goalId?: number): Promise<{ projects: Project[] }> {
    return this.get<{ projects: Project[] }>('/plan/projects', { area_id: areaId, goal_id: goalId });
  }

  createProject(input: {
    title: string;
    area_id?: number;
    goal_id?: number | null;
    status?: string;
    target_date?: string;
  }): Promise<Project> {
    return this.post<Project>('/plan/projects', input);
  }

  updateProject(id: number, input: Record<string, unknown>): Promise<Project> {
    return this.patch<Project>(`/plan/projects/${id}`, input);
  }

  deleteProject(id: number): Promise<void> {
    return this.delete(`/plan/projects/${id}`);
  }

  listCommitments(query: {
    status?: string;
    kind?: string;
    area_id?: number;
    project_id?: number;
    goal_id?: number;
    from?: string;
    to?: string;
    limit?: number;
    cursor?: string | null;
  } = {}): Promise<CommitmentPage> {
    return this.get<CommitmentPage>('/plan/commitments', query);
  }

  /** Capture: title is the only required field (friction budget). */
  createCommitment(input: {
    title: string;
    kind?: Commitment['kind'];
    area_id?: number;
    status?: Commitment['status'];
    importance?: number;
    urgency?: number;
    due_date?: string | null;
    due_at?: string | null;
    scheduled_date?: string | null;
    notes?: string | null;
    recurrence_rrule?: string | null;
    habit_target_count?: number | null;
    habit_unit?: string | null;
  }): Promise<Commitment> {
    return this.post<Commitment>('/plan/commitments', input);
  }

  updateCommitment(id: number, input: Record<string, unknown>): Promise<Commitment> {
    return this.patch<Commitment>(`/plan/commitments/${id}`, input);
  }

  completeCommitment(id: number, input: Record<string, unknown> = {}): Promise<Commitment> {
    return this.post<Commitment>(`/plan/commitments/${id}/complete`, input);
  }

  reopenCommitment(id: number): Promise<Commitment> {
    return this.post<Commitment>(`/plan/commitments/${id}/reopen`, {});
  }

  deleteCommitment(id: number): Promise<void> {
    return this.delete(`/plan/commitments/${id}`);
  }

  logCommitment(id: number, input: {
    occurrence_date?: string;
    status?: 'done' | 'skipped' | 'partial';
    quantity?: number;
    note?: string;
  }): Promise<CommitmentLog> {
    return this.post<CommitmentLog>(`/plan/commitments/${id}/log`, input);
  }

  rescheduleCommitment(id: number, input: { due_date?: string; scheduled_date?: string; due_at?: string }): Promise<Commitment> {
    return this.post<Commitment>(`/plan/commitments/${id}/reschedule`, input);
  }

  getInbox(limit = 50): Promise<CommitmentPage> {
    return this.get<CommitmentPage>('/plan/inbox', { limit });
  }

  triageInbox(id: number, input: Record<string, unknown>): Promise<Commitment> {
    return this.post<Commitment>(`/plan/inbox/${id}/triage`, input);
  }

  listTags(): Promise<{ tags: Tag[] }> {
    return this.get<{ tags: Tag[] }>('/plan/tags');
  }

  createTag(input: { name: string; color?: string | null }): Promise<Tag> {
    return this.post<Tag>('/plan/tags', input);
  }

  setCommitmentTags(id: number, tagIds: number[]): Promise<{ tags: Tag[] }> {
    return this.put<{ tags: Tag[] }>(`/plan/commitments/${id}/tags`, { tag_ids: tagIds });
  }

  getDependencies(id: number): Promise<{
    depends_on: { id: number; other_id: number; other_title: string; kind: string }[];
    blocks: { id: number; other_id: number; other_title: string; kind: string }[];
  }> {
    return this.get(`/plan/commitments/${id}/dependencies`);
  }

  addDependency(id: number, dependsOnId: number): Promise<unknown> {
    return this.post(`/plan/commitments/${id}/dependencies`, { depends_on_id: dependsOnId });
  }

  removeDependency(id: number, dependencyId: number): Promise<void> {
    return this.delete(`/plan/commitments/${id}/dependencies/${dependencyId}`);
  }

  getHabitAdherence(from?: string, to?: string): Promise<HabitAdherenceReport> {
    return this.get<HabitAdherenceReport>('/plan/habits/adherence', { from, to });
  }

  getPlanView(
    view: 'today' | 'board' | 'calendar',
    query: Record<string, string | undefined> = {},
  ): Promise<unknown> {
    return this.get(`/plan/views/${view}`, query);
  }

  getBoard(): Promise<BoardView> {
    return this.getPlanView('board') as Promise<BoardView>;
  }

  getCalendar(from?: string, to?: string): Promise<CalendarView> {
    return this.getPlanView('calendar', { from, to }) as Promise<CalendarView>;
  }

  listStudyItems(from?: string, to?: string): Promise<{ items: StudyItem[] }> {
    return this.get<{ items: StudyItem[] }>('/plan/study-items', { from, to });
  }

  completeStudyItem(ref: string, note?: string): Promise<StudyItem> {
    return this.post<StudyItem>(`/plan/study-items/${encodeURIComponent(ref)}/complete`, { note });
  }

  // -- Life OS: Time --------------------------------------------------------

  listCalendars(): Promise<{ calendars: TimeCalendar[] }> {
    return this.get<{ calendars: TimeCalendar[] }>('/time/calendars');
  }

  createCalendar(input: {
    name: string;
    kind?: string;
    source?: string;
    color?: string | null;
  }): Promise<TimeCalendar> {
    return this.post<TimeCalendar>('/time/calendars', input);
  }

  updateCalendar(id: number, input: Record<string, unknown>): Promise<TimeCalendar> {
    return this.patch<TimeCalendar>(`/time/calendars/${id}`, input);
  }

  deleteCalendar(id: number): Promise<void> {
    return this.delete(`/time/calendars/${id}`);
  }

  syncCalendar(id: number): Promise<CalendarSyncResult> {
    return this.post<CalendarSyncResult>(`/time/calendars/${id}/sync`, {});
  }

  listEvents(query: {
    from?: string;
    to?: string;
    calendar?: number;
    q?: string;
    limit?: number;
  } = {}): Promise<{ events: CalendarEvent[] }> {
    return this.get<{ events: CalendarEvent[] }>('/time/events', query);
  }

  createEvent(input: CalendarEventInput): Promise<CalendarEvent> {
    return this.post<CalendarEvent>('/time/events', input);
  }

  updateEvent(id: number, input: Partial<CalendarEventInput>): Promise<CalendarEvent> {
    return this.patch<CalendarEvent>(`/time/events/${id}`, input);
  }

  deleteEvent(id: number): Promise<void> {
    return this.delete(`/time/events/${id}`);
  }

  getAgenda(date?: string, days?: number): Promise<AgendaPayload> {
    return this.get<AgendaPayload>('/time/agenda', { date, days });
  }

  getFreeSlots(from: string, to: string, minutes = 30): Promise<{ slots: FreeSlot[] }> {
    return this.get<{ slots: FreeSlot[] }>('/time/free-slots', { from, to, minutes });
  }

  /** T7 read-only "plan my day" suggestion (design/10 §10.8). */
  suggestPlan(date: string): Promise<PlanSuggestionResponse> {
    return this.get<PlanSuggestionResponse>('/time/plan/suggest', { date });
  }

  listEntries(query: { from?: string; to?: string; limit?: number } = {}): Promise<{
    entries: TimeEntry[];
  }> {
    return this.get<{ entries: TimeEntry[] }>('/time/entries', query);
  }

  createEntry(input: TimeEntryInput): Promise<TimeEntry> {
    return this.post<TimeEntry>('/time/entries', input);
  }

  /** Starts the single active timer; the server rejects a second running entry. */
  startTimer(input: { title?: string } = {}): Promise<TimeEntry> {
    return this.post<TimeEntry>('/time/entries/start', input);
  }

  updateEntry(id: number, input: Partial<TimeEntryInput>): Promise<TimeEntry> {
    return this.patch<TimeEntry>(`/time/entries/${id}`, input);
  }

  deleteEntry(id: number): Promise<void> {
    return this.delete(`/time/entries/${id}`);
  }

  stopEntry(id: number): Promise<TimeEntry> {
    return this.post<TimeEntry>(`/time/entries/${id}/stop`, {});
  }

  getTimeSummary(query: {
    from?: string;
    to?: string;
    group_by?: SummaryGroup;
  }): Promise<TimeSummary> {
    return this.get<TimeSummary>('/time/summary', query);
  }

  // -- Life OS: Money -------------------------------------------------------

  listMoneyAccounts(): Promise<{ accounts: MoneyAccount[] }> {
    return this.get<{ accounts: MoneyAccount[] }>('/money/accounts');
  }

  createMoneyAccount(input: MoneyAccountInput): Promise<MoneyAccount> {
    return this.post<MoneyAccount>('/money/accounts', input);
  }

  updateMoneyAccount(id: number, input: Partial<MoneyAccountInput>): Promise<MoneyAccount> {
    return this.patch<MoneyAccount>(`/money/accounts/${id}`, input);
  }

  deleteMoneyAccount(id: number): Promise<void> {
    return this.delete(`/money/accounts/${id}`);
  }

  listMoneyBalances(): Promise<{ balances: MoneyBalance[] }> {
    return this.get<{ balances: MoneyBalance[] }>('/money/balances');
  }

  createMoneyBalance(input: MoneyBalanceInput): Promise<MoneyBalance> {
    return this.post<MoneyBalance>('/money/balances', input);
  }

  updateMoneyBalance(id: number, input: Partial<MoneyBalanceInput>): Promise<MoneyBalance> {
    return this.patch<MoneyBalance>(`/money/balances/${id}`, input);
  }

  deleteMoneyBalance(id: number): Promise<void> {
    return this.delete(`/money/balances/${id}`);
  }

  listMoneyCategories(): Promise<{ categories: MoneyCategory[] }> {
    return this.get<{ categories: MoneyCategory[] }>('/money/categories');
  }

  createMoneyCategory(input: MoneyCategoryInput): Promise<MoneyCategory> {
    return this.post<MoneyCategory>('/money/categories', input);
  }

  updateMoneyCategory(id: number, input: Partial<MoneyCategoryInput>): Promise<MoneyCategory> {
    return this.patch<MoneyCategory>(`/money/categories/${id}`, input);
  }

  deleteMoneyCategory(id: number): Promise<void> {
    return this.delete(`/money/categories/${id}`);
  }

  listMoneyTransactions(query: {
    from?: string;
    to?: string;
    account?: number;
    category?: number;
    q?: string;
    limit?: number;
  } = {}): Promise<{ transactions: MoneyTransaction[] }> {
    return this.get<{ transactions: MoneyTransaction[] }>('/money/transactions', query);
  }

  /** Amounts are INTEGER minor units — never send a decimal CZK value here. */
  createMoneyTransaction(input: MoneyTransactionInput): Promise<MoneyTransaction> {
    return this.post<MoneyTransaction>('/money/transactions', input);
  }

  updateMoneyTransaction(
    id: number,
    input: Partial<MoneyTransactionInput>,
  ): Promise<MoneyTransaction> {
    return this.patch<MoneyTransaction>(`/money/transactions/${id}`, input);
  }

  deleteMoneyTransaction(id: number): Promise<void> {
    return this.delete(`/money/transactions/${id}`);
  }

  importMoneyCsv(input: {
    filename: string;
    csv: string;
    profile_id?: number;
    account_id?: number;
  }): Promise<MoneyImportBatch> {
    return this.post<MoneyImportBatch>('/money/imports', input);
  }

  getMoneyImport(id: number | string): Promise<MoneyImportBatch> {
    return this.get<MoneyImportBatch>(`/money/imports/${encodeURIComponent(String(id))}`);
  }

  listMoneyImportProfiles(): Promise<{ profiles: MoneyImportProfile[] }> {
    return this.get<{ profiles: MoneyImportProfile[] }>('/money/import-profiles');
  }

  createMoneyImportProfile(input: {
    name: string;
    account_id?: number | null;
    delimiter?: string;
    encoding?: string;
    date_format?: string;
    decimal_sep?: string;
    invert_amount?: boolean;
    skip_rows?: number;
    column_map_json?: Record<string, unknown>;
    enabled?: boolean;
  }): Promise<MoneyImportProfile> {
    return this.post<MoneyImportProfile>('/money/import-profiles', input);
  }

  updateMoneyImportProfile(
    id: number,
    input: Record<string, unknown>,
  ): Promise<MoneyImportProfile> {
    return this.patch<MoneyImportProfile>(`/money/import-profiles/${id}`, input);
  }

  deleteMoneyImportProfile(id: number): Promise<void> {
    return this.delete(`/money/import-profiles/${id}`);
  }

  listMoneyRules(): Promise<{ rules: MoneyRule[] }> {
    return this.get<{ rules: MoneyRule[] }>('/money/rules');
  }

  createMoneyRule(input: Record<string, unknown>): Promise<MoneyRule> {
    return this.post<MoneyRule>('/money/rules', input);
  }

  updateMoneyRule(id: number, input: Record<string, unknown>): Promise<MoneyRule> {
    return this.patch<MoneyRule>(`/money/rules/${id}`, input);
  }

  deleteMoneyRule(id: number): Promise<void> {
    return this.delete(`/money/rules/${id}`);
  }

  listMoneyBudgets(): Promise<{ budgets: MoneyBudget[] }> {
    return this.get<{ budgets: MoneyBudget[] }>('/money/budgets');
  }

  upsertMoneyBudget(input: MoneyBudgetInput): Promise<MoneyBudget> {
    return this.put<MoneyBudget>('/money/budgets', input);
  }

  getMoneyOverview(month?: string): Promise<MoneyOverview> {
    return this.get<MoneyOverview>('/money/overview', { month });
  }

  getNetWorth(): Promise<MoneyNetWorth> {
    return this.get<MoneyNetWorth>('/money/net-worth');
  }

  listMoneyRecurring(): Promise<{ series: MoneyRecurring[] }> {
    return this.get<{ series: MoneyRecurring[] }>('/money/recurring');
  }

  getMoneyInsights(): Promise<MoneyInsights> {
    return this.get<MoneyInsights>('/money/insights');
  }

  listUncategorized(): Promise<{ transactions: MoneyTransaction[] }> {
    return this.get<{ transactions: MoneyTransaction[] }>('/money/uncategorized');
  }

  // -- Life OS: Body --------------------------------------------------------

  listBodyMeasurements(
    query: { kind?: string; from?: string; to?: string; limit?: number } = {},
  ): Promise<{ measurements: BodyMeasurement[] }> {
    return this.get<{ measurements: BodyMeasurement[] }>('/body/measurements', query);
  }

  createBodyMeasurement(input: BodyMeasurementInput): Promise<BodyMeasurement> {
    return this.post<BodyMeasurement>('/body/measurements', input);
  }

  bulkBodyMeasurements(input: {
    measurements: BodyMeasurementInput[];
  }): Promise<BodyMeasurementBulkResult> {
    return this.post<BodyMeasurementBulkResult>('/body/measurements/bulk', input);
  }

  getBodySummary(period: BodySummaryPeriod = 'week', date?: string): Promise<BodySummary> {
    return this.get<BodySummary>('/body/summary', { period, date });
  }

  listBodyWorkouts(
    query: { from?: string; to?: string; kind?: string; limit?: number } = {},
  ): Promise<{ workouts: BodyWorkout[] }> {
    return this.get<{ workouts: BodyWorkout[] }>('/body/workouts', query);
  }

  createBodyWorkout(input: BodyWorkoutInput): Promise<BodyWorkout> {
    return this.post<BodyWorkout>('/body/workouts', input);
  }

  updateBodyWorkout(id: number, input: Partial<BodyWorkoutInput>): Promise<BodyWorkout> {
    return this.patch<BodyWorkout>(`/body/workouts/${id}`, input);
  }

  deleteBodyWorkout(id: number): Promise<void> {
    return this.delete(`/body/workouts/${id}`);
  }

  listBodyNutrition(
    query: { from?: string; to?: string; meal?: BodyMeal; limit?: number } = {},
  ): Promise<{ entries: BodyNutritionEntry[] }> {
    return this.get<{ entries: BodyNutritionEntry[] }>('/body/nutrition', query);
  }

  createBodyNutrition(input: BodyNutritionInput): Promise<BodyNutritionEntry> {
    return this.post<BodyNutritionEntry>('/body/nutrition', input);
  }

  updateBodyNutrition(id: number, input: Partial<BodyNutritionInput>): Promise<BodyNutritionEntry> {
    return this.patch<BodyNutritionEntry>(`/body/nutrition/${id}`, input);
  }

  deleteBodyNutrition(id: number): Promise<void> {
    return this.delete(`/body/nutrition/${id}`);
  }

  /** Offline food cache; empty until an Open Food Facts sync has run. */
  searchBodyFoods(q: string): Promise<{ foods: BodyFood[] }> {
    return this.get<{ foods: BodyFood[] }>('/body/foods/search', { q });
  }

  // -- Life OS: Mind ---------------------------------------------------------

  /** Indexed journal metadata; the vault markdown is read on demand only. */
  listJournal(from?: string, to?: string): Promise<{ entries: JournalEntry[] }> {
    return this.get<{ entries: JournalEntry[] }>('/mind/journal', { from, to });
  }

  getJournalEntry(date: string): Promise<JournalDetail> {
    return this.get<JournalDetail>(`/mind/journal/${encodeURIComponent(date)}`);
  }

  reindexJournal(): Promise<JournalReindexResult> {
    return this.post<JournalReindexResult>('/mind/journal/reindex', {});
  }

  listReading(query: {
    kind?: ReadingKind;
    status?: ReadingStatus;
    q?: string;
  } = {}): Promise<{ items: ReadingItem[] }> {
    return this.get<{ items: ReadingItem[] }>('/mind/reading', query);
  }

  createReading(input: ReadingItemInput): Promise<ReadingItem> {
    return this.post<ReadingItem>('/mind/reading', input);
  }

  updateReading(id: number, input: Partial<ReadingItemInput>): Promise<ReadingItem> {
    return this.patch<ReadingItem>(`/mind/reading/${id}`, input);
  }

  deleteReading(id: number): Promise<void> {
    return this.delete(`/mind/reading/${id}`);
  }

  listLearning(query: {
    domain?: LearningDomain;
    status?: LearningStatus;
  } = {}): Promise<{ tracks: LearningTrack[] }> {
    return this.get<{ tracks: LearningTrack[] }>('/mind/learning', query);
  }

  createLearning(input: LearningTrackInput): Promise<LearningTrack> {
    return this.post<LearningTrack>('/mind/learning', input);
  }

  updateLearning(id: number, input: Partial<LearningTrackInput>): Promise<LearningTrack> {
    return this.patch<LearningTrack>(`/mind/learning/${id}`, input);
  }

  deleteLearning(id: number): Promise<void> {
    return this.delete(`/mind/learning/${id}`);
  }

  // -- Life OS: Life ---------------------------------------------------------

  listContacts(query: { relation?: string; q?: string } = {}): Promise<{ contacts: Contact[] }> {
    return this.get<{ contacts: Contact[] }>('/life/contacts', query);
  }

  createContact(input: ContactInput): Promise<Contact> {
    return this.post<Contact>('/life/contacts', input);
  }

  updateContact(id: number, input: Partial<ContactInput>): Promise<Contact> {
    return this.patch<Contact>(`/life/contacts/${id}`, input);
  }

  deleteContact(id: number): Promise<void> {
    return this.delete(`/life/contacts/${id}`);
  }

  /** Creating an interaction also advances the contact's last_contact_on server-side. */
  listContactInteractions(contactId: number): Promise<{ interactions: Interaction[] }> {
    return this.get<{ interactions: Interaction[] }>(`/life/contacts/${contactId}/interactions`);
  }

  createContactInteraction(contactId: number, input: InteractionInput): Promise<Interaction> {
    return this.post<Interaction>(`/life/contacts/${contactId}/interactions`, input);
  }

  listBirthdays(days = 14): Promise<{ birthdays: BirthdayAlert[] }> {
    return this.get<{ birthdays: BirthdayAlert[] }>('/life/birthdays', { days });
  }

  listDocuments(query: { kind?: string } = {}): Promise<{ documents: Document[] }> {
    return this.get<{ documents: Document[] }>('/life/documents', query);
  }

  createDocument(input: DocumentInput): Promise<Document> {
    return this.post<Document>('/life/documents', input);
  }

  updateDocument(id: number, input: Partial<DocumentInput>): Promise<Document> {
    return this.patch<Document>(`/life/documents/${id}`, input);
  }

  deleteDocument(id: number): Promise<void> {
    return this.delete(`/life/documents/${id}`);
  }

  listExpiringDocuments(days = 14): Promise<{ documents: ExpiringDocument[] }> {
    return this.get<{ documents: ExpiringDocument[] }>('/life/documents/expiring', { days });
  }

  listInventory(query: { category?: string; q?: string } = {}): Promise<{ items: InventoryItem[] }> {
    return this.get<{ items: InventoryItem[] }>('/life/inventory', query);
  }

  createInventoryItem(input: InventoryItemInput): Promise<InventoryItem> {
    return this.post<InventoryItem>('/life/inventory', input);
  }

  updateInventoryItem(id: number, input: Partial<InventoryItemInput>): Promise<InventoryItem> {
    return this.patch<InventoryItem>(`/life/inventory/${id}`, input);
  }

  deleteInventoryItem(id: number): Promise<void> {
    return this.delete(`/life/inventory/${id}`);
  }

  listMaintenance(
    query: { target_type?: string; status?: string } = {},
  ): Promise<{ rules: MaintenanceRule[] }> {
    return this.get<{ rules: MaintenanceRule[] }>('/life/maintenance', query);
  }

  createMaintenanceRule(input: MaintenanceRuleInput): Promise<MaintenanceRule> {
    return this.post<MaintenanceRule>('/life/maintenance', input);
  }

  /** Marking done sends last_done_on=today; the server recomputes next_due_on. */
  updateMaintenanceRule(id: number, input: Partial<MaintenanceRuleInput>): Promise<MaintenanceRule> {
    return this.patch<MaintenanceRule>(`/life/maintenance/${id}`, input);
  }

  deleteMaintenanceRule(id: number): Promise<void> {
    return this.delete(`/life/maintenance/${id}`);
  }

  listDueMaintenance(days = 14): Promise<{ rules: DueMaintenanceRule[] }> {
    return this.get<{ rules: DueMaintenanceRule[] }>('/life/maintenance/due', { days });
  }

  // -- Life OS: System ------------------------------------------------------

  listModules(): Promise<{ modules: ModuleToggle[] }> {
    return this.get<{ modules: ModuleToggle[] }>('/system/modules');
  }

  setModule(name: string, enabled: boolean): Promise<ModuleToggle> {
    return this.patch<ModuleToggle>(`/system/modules/${encodeURIComponent(name)}`, { enabled });
  }

  // -- Ego Jinpachi (design/11) --------------------------------------------

  getEgoStatus(): Promise<EgoStatus> {
    return this.get<EgoStatus>('/ego/status');
  }

  getEgoContext(): Promise<Record<string, unknown>> {
    return this.get<Record<string, unknown>>('/ego/context');
  }

  getEgoMessages(
    query: { channel?: EgoChannel; external_id?: string; limit?: number } = {},
  ): Promise<EgoMessageList> {
    return this.get<EgoMessageList>('/ego/messages', query);
  }

  chatWithEgo(input: {
    message: string;
    channel?: EgoChannel;
    external_id?: string;
  }): Promise<EgoChatResult> {
    return this.post<EgoChatResult>('/ego/chat', input);
  }

  scanEgo(): Promise<EgoScanResult> {
    return this.post<EgoScanResult>('/ego/scan', {});
  }

  nudgeEgo(): Promise<EgoNudgeResult> {
    return this.post<EgoNudgeResult>('/ego/nudge', {});
  }

  getEgoNudges(limit = 20): Promise<EgoNudgeList> {
    return this.get<EgoNudgeList>('/ego/nudges', { limit });
  }

  testEgoTelegram(): Promise<EgoTelegramTestResult> {
    return this.post<EgoTelegramTestResult>('/ego/telegram/test', {});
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
