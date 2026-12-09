export interface ErrorEnvelope {
  error?: {
    code?: string;
    message?: string;
  };
}

export interface AuthStatus {
  authenticated: boolean;
  pin_required: boolean;
  totp_required: boolean;
}

export interface Deck {
  id: number;
  name: string;
}

export interface DeckPage {
  decks: Deck[];
  next_cursor: string | null;
}

export interface Card {
  id: number;
  note_id: number;
  deck_id: number | null;
  ord: number;
  due: number | null;
  source: string;
  model_id: number | null;
  flds: string;
  sfld: string;
  tags: string;
  deck_name: string | null;
  difficulty?: number | null;
  stability?: number | null;
  state?: number | null;
  lapses?: number | null;
  reps?: number | null;
  last_review?: number | null;
  last_rating?: number | null;
}

export interface CardPage {
  cards: Card[];
  next_cursor: string | null;
}

/** A distinct note tag offered in the Review page filter menu. */
export interface CardTag {
  name: string;
  card_count: number;
}

export interface CardTagList {
  tags: CardTag[];
  deck_id: number | null;
}

/** Numeric FSRS lifecycle encoding: 0 New, 1 Review, 2 Relearning, 3 Learning. */
export type CardLifecycle = 0 | 1 | 2 | 3;

export interface CardState {
  stability: number;
  difficulty: number;
  lapses: number;
  reps: number;
  state: CardLifecycle | number;
}

export interface Review {
  id: number;
  card_id: number;
  review_time: number;
  delta_t: number;
  rating: number;
  review_state: number;
  duration_ms: number;
  sibling_key: string | null;
  reveal_ms?: number | null;
  rate_ms?: number | null;
  session_pos?: number | null;
  session_id?: string | null;
  confidence?: number | null;
}

export interface ReviewPage {
  reviews: Review[];
  next_cursor: string | null;
}

export interface ReviewResult {
  review_id?: number | null;
  card_id: number;
  rating: number;
  duration_ms: number;
  reveal_ms?: number | null;
  rate_ms?: number | null;
  session_pos?: number | null;
  session_id?: string | null;
  confidence?: number | null;
  delta_t_days: number;
  updated_state: CardState;
}

export interface UndoResult {
  ok: boolean;
  review_id: number;
  card_id: number;
  card: Card;
}

export interface QueueCard {
  id: number;
  note_id: number;
  deck_id: number | null;
  ord: number;
  due: number | null;
  stability: number | null;
  difficulty: number | null;
  last_review: number | null;
  lapses: number | null;
  reps: number | null;
  state: number | string | null;
}

export interface SessionPlan {
  session_id: string;
  queue: QueueCard[];
  max_cards: number;
  easy_day_factor: number;
  cooldown_seconds: number;
  sibling_key: string | null;
  tags?: string[];
  tag_match?: 'all' | 'any';
}

/** Read-only "review backlog vs. next gate-critical problem" proposal. */
export interface DayPlanEntry {
  kind: 'solve' | 'review';
  position?: number;
  card_id?: number;
  node_id?: string;
  node_name?: string;
  problem_id?: string;
  statement?: string;
  stars?: number;
  unlocks?: string[];
  descendants?: number;
}

export interface DayPlan {
  generated_at: string;
  reviews: { backlog: number; queue: DayPlanEntry[] };
  skills: {
    available_nodes: number;
    next: DayPlanEntry[];
  };
  proposal: DayPlanEntry[];
  policy: {
    solve_first: boolean;
    reviews_required_before_solving: boolean;
    note: string;
  };
  max_cards: number;
  deck_id: number | null;
  tags?: string[];
  tag_match?: 'all' | 'any';
}

/** Derived status of a skill node: gate met, prereqs satisfied, or blocked. */
export type SkillNodeStatus = 'mastered' | 'available' | 'locked';

export type SkillNodeKind = 'concept' | 'skill' | 'checkpoint';

export type SkillCheckpointStatus = 'passed' | 'failed' | 'not-attempted';

export interface SkillProblem {
  id: string;
  stars: number;
  solved: boolean;
  solved_at: string | null;
  statement: string;
  solution: string;
  solution_provenance: string;
  solution_source: string;
}

export interface SkillGate {
  min_solved: number | null;
  min_stars: number | null;
  checkpoint: string | null;
}

export interface SkillNodeProgress {
  solved: number;
  stars: number;
  required_solved: number | null;
  required_stars: number | null;
  met: boolean;
  checkpoint_status: SkillCheckpointStatus | null;
  score: number | null;
  max_score: number | null;
  attempted_at: string | null;
  note: string;
}

export interface SkillNode {
  id: string;
  branch: string;
  name: string;
  tags: string[];
  kind: SkillNodeKind;
  prereq: string[];
  unlock: string[];
  gate: SkillGate;
  sources: unknown[];
  problems: SkillProblem[];
  status: SkillNodeStatus;
  progress: SkillNodeProgress;
}

export interface SkillBranch {
  id: string;
  title: string;
  description: string;
  data_version: number;
  synced_at: string;
  node_count: number;
  counts: Record<SkillNodeStatus, number>;
}

export interface SkillEdge {
  source: string;
  target: string;
}

export interface SkillSummary {
  nodes: number;
  mastered: number;
  available: number;
  locked: number;
  solved_problems: number;
  checkpoints_passed: number;
  branches: number;
  edges: number;
}

/** Read-only tree snapshot; statuses and gate progress are derived server-side. */
export interface SkillTree {
  branches: SkillBranch[];
  nodes: SkillNode[];
  edges: SkillEdge[];
  summary: SkillSummary;
}

export interface MintedCard extends Card {
  created: boolean;
  created_at?: string;
}

export interface ImportJob {
  job_id: string;
  status: string;
  kind: string;
  summary?: Record<string, unknown>;
  recorded_at?: string;
  created_at?: string;
  updated_at?: string;
  run_id?: number | null;
  run_status?: string | null;
  error?: string | null;
  log?: unknown;
  merged?: Record<string, number>;
}

export interface ImportJobList {
  items: ImportJob[];
}

export interface ApkgImportResult {
  status: string;
  job_id: string;
  merged?: Record<string, number>;
}

export interface Attachment {
  name: string;
  size: number;
  sha256: string;
  content_type: string;
  url: string;
  created_at?: string;
  modified_at?: string;
}

export interface AttachmentList {
  attachments: Attachment[];
}

export interface ExportFile {
  path: string;
  size: number;
  sha256: string;
}

export interface ExportManifest {
  export_id: string;
  created_at: string;
  created_by: string;
  scopes: string[];
  unsupported_scopes: string[];
  scope_notes?: Record<string, string>;
  files: ExportFile[];
  schema_versions: Record<string, number>;
  includes_secrets: false;
}

export interface ExportEntry {
  export_id: string;
  manifest: ExportManifest;
}

export interface ExportList {
  exports: ExportEntry[];
}

export interface ExportCreated {
  export_id: string;
  manifest: ExportManifest;
}

export interface JobRunSummary {
  id: number;
  status: string;
  summary?: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface JobSummary {
  name: string;
  description: string;
  schedule: unknown;
  enabled: boolean;
  idempotency_scope: string;
  last_run: JobRunSummary | null;
}

export interface JobList {
  jobs: JobSummary[];
}

export interface JobRun {
  id: number;
  status: string;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
  run_key: string | null;
}

export interface JobLogEntry {
  id: number;
  run_id: number;
  ts: string;
  level: string;
  message: string;
}

export interface JobDetail {
  job: Omit<JobSummary, 'last_run'>;
  runs: JobRun[];
  logs: JobLogEntry[];
}

export interface JobRunResult {
  ok: boolean;
  summary: string;
  counters: Record<string, unknown>;
  run_id: number | null;
}

export interface Health {
  status: string;
  version: string;
}

export interface Readiness {
  ready: boolean;
  db: string;
  checks: { data_dir?: boolean };
}

export interface RuntimeConfig {
  version: string;
  bind: string;
  port: number;
  debug: boolean;
  flags: {
    tailscale_only: boolean;
    sis_enabled: boolean;
    sis_automation: boolean;
  };
}

/**
 * Integration source from GET /system/sources (design/10 §10.13). `config_hint`
 * carries env var NAMES only — secrets never leave the server.
 */
export interface IntegrationSource {
  id: number | string;
  kind: string;
  name: string;
  enabled: boolean;
  status: string;
  last_sync_at: string | null;
  last_error: string | null;
  config_hint: string;
  manual_fallback: string;
}

/** Response from POST /system/sources/:id/sync. */
export interface SourceSyncResult {
  id: number | string;
  name: string;
  status: string;
  last_sync_at: string | null;
  message: string;
  counters: Record<string, unknown>;
}

/** Body of PATCH /system/sources/:id — the kill switch. */
export interface IntegrationSourceInput {
  enabled: boolean;
}

/** One hit from GET /system/search (design/10 §10.25). */
export interface SearchResult {
  entity_type: string;
  entity_id: number;
  title: string;
  body: string;
}

/** Response from GET /system/search?q=... — journal bodies are not indexed. */
export interface SearchResponse {
  query: string;
  results: SearchResult[];
}

export interface RecodexStatus {
  status: string;
  last_synced: string | null;
}

export interface RecodexSyncResult {
  status: string;
  job_id: string;
  synced: Record<string, number>;
}

/** One post in an OWL topic thread. */
export interface OwlPost {
  id: number;
  topic_id: number;
  post_key: string;
  author: string | null;
  kind: string | null;
  posted_at: string | null;
  posted_at_raw: string | null;
  points: number | null;
  points_raw: string | null;
  comment: string | null;
  synced_at: string | null;
}

/** One OWL topic (homework, exam, …) with its comment thread. */
export interface OwlTopic {
  id: number;
  course_id: number;
  tident: string;
  title: string;
  url: string | null;
  type: string | null;
  deadline: string | null;
  deadline_raw: string | null;
  points: number | null;
  points_raw: string | null;
  max_points: number | null;
  binary: boolean;
  position: number | null;
  synced_at: string | null;
  posts: OwlPost[];
}

/** One OWL course with its topics. */
export interface OwlCourse {
  id: number;
  sident: string;
  cident: string;
  name: string;
  semester: string | null;
  url: string | null;
  is_teacher: boolean;
  total_points: number | null;
  total_max: number | null;
  pass_threshold: number | null;
  synced_at: string | null;
  topics: OwlTopic[];
}

export interface OwlOverview {
  status: string;
  configured: boolean;
  auth_mode: 'access_key' | 'session_cookie' | null;
  last_synced: string | null;
  last_run: {
    status: string;
    started_at: string | null;
    finished_at: string | null;
    courses: number;
    topics: number;
    posts: number;
    error: string | null;
  } | null;
  counts: {
    courses: number;
    topics: number;
    posts: number;
  };
  courses: OwlCourse[];
}

export interface OwlSyncResult {
  status: string;
  job_id: string;
  synced: Record<string, number>;
}

export interface SisGrade {
  id: number;
  course_code: string | null;
  course_name: string | null;
  semester: string | null;
  control_type: string | null;
  grade_value: number | string | null;
  credits: number | null;
  recognized: boolean | null;
  attempt: number | null;
  passed: boolean | null;
  imported_at: string | null;
  source: string | null;
  checksum: string | null;
  parsed_at: string | null;
}

export interface SisGradePage {
  grades: SisGrade[];
  next_cursor: string | null;
}

export interface SisImportResult {
  count: number;
  inserted: number;
  updated: number;
  warnings: string[];
  provenance: Record<string, unknown>;
  job_id: string;
  grades: Record<string, unknown>[];
}

export interface ScholarshipCourse {
  course_code: string;
  course_name?: string | null;
  control_type: string;
  grade_value: number;
  credits: number;
  recognized: boolean;
}

export interface ScholarshipRequest {
  results: ScholarshipCourse[];
  group: string;
  year_of_study?: number | null;
  semester?: number | null;
  standard_duration_years?: number | null;
  credits_obtained_year?: number | null;
  credits_obtained_total?: number | null;
}

export interface ScholarshipCheck {
  name?: string;
  label?: string;
  passed?: boolean;
  ok?: boolean;
  message?: string;
  [key: string]: unknown;
}

export interface ScholarshipGroup {
  group?: string;
  name?: string;
  eligible?: boolean;
  amount_kc?: number | null;
  [key: string]: unknown;
}

export type StudyStatus = 'ok' | 'at_risk' | 'failed' | 'unknown';

export interface StudyComponent {
  component: string;
  current: number | null;
  required: number | null;
  maximum: number | null;
  status: StudyStatus;
  detail: Record<string, unknown>;
}

export interface StudyAssignment {
  id: number;
  title: string;
  due_at: string | null;
  max_points: number | null;
  points: number | null;
  bonus_points?: number | null;
  total_points?: number | null;
  is_bonus?: boolean;
  tests_passed: number | null;
  tests_total: number | null;
  verdict: string | null;
  status: StudyStatus;
}

export interface StudyEntry {
  id: number;
  course_id: number;
  kind: string;
  name: string | null;
  score: number | null;
  max_score: number | null;
  passed: boolean | null;
  occurred_at: string | null;
  note: string | null;
}

export interface StudyCourse {
  id: number;
  code: string;
  name: string;
  semester: string | null;
  source: string;
  exam_required: boolean;
  status: StudyStatus;
  components: StudyComponent[];
  assignments: StudyAssignment[];
  entries: StudyEntry[];
  refreshed_at: string | null;
  detail: Record<string, unknown>;
}

export interface StudySummary {
  credits_earned: number;
  credits_attempted: number;
  weighted_average: number | null;
  graded_courses: number;
  failed_courses: number;
  recognized_courses: number;
}

export interface StudyOverview {
  generated_at: string;
  summary: StudySummary;
  grades: SisGrade[];
  courses: StudyCourse[];
}

export interface StudyEntryInput {
  kind: string;
  name?: string | null;
  score?: number | null;
  max_score?: number | null;
  passed?: boolean | null;
  occurred_at?: string | null;
  note?: string | null;
}

export interface StudyRefreshCourse {
  id: number;
  source: string;
  status: string;
  message: string | null;
}

export interface StudyRefreshResult {
  status: string;
  courses: StudyRefreshCourse[];
  errors: string[];
}

export interface StudyRequirementInput {
  component: string;
  target: number | null;
  config: Record<string, unknown>;
  rule_version?: string;
}

export interface StudyRequirementsResult {
  requirements: StudyRequirementInput[];
}

export interface ScholarshipResult {
  weighted_average: number | null;
  total_credits_included: number;
  total_weighted_sum: number;
  gradeable_results_count: number;
  base_checks: ScholarshipCheck[];
  base_eligible: boolean;
  groups: ScholarshipGroup[];
  best_group: ScholarshipGroup | null;
  amount_kc: number | null;
  rule_version: string;
  effective_from: string;
  period_id?: number | null;
  result_id?: number | null;
}

export interface SkillCheckpointInput {
  status: SkillCheckpointStatus;
  score?: number | null;
  max_score?: number | null;
  note?: string;
}

// ---------------------------------------------------------------------------
// Life OS (design/10) — Plan, Today and platform types.
// ---------------------------------------------------------------------------

export type CommitmentKind = 'task' | 'habit' | 'deadline' | 'chore' | 'renewal' | 'errand';
export type CommitmentStatus = 'inbox' | 'todo' | 'doing' | 'waiting' | 'done' | 'cancelled';
export type Quadrant = 'do' | 'schedule' | 'delegate' | 'eliminate';
export type LogStatus = 'done' | 'skipped' | 'partial';

export interface Area {
  id: number;
  name: string;
  slug: string;
  kind: string;
  color: string | null;
  position: number;
  meta: Record<string, unknown>;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface Goal {
  id: number;
  area_id: number;
  title: string;
  description: string;
  horizon: string | null;
  target_date: string | null;
  status: 'active' | 'on_hold' | 'done' | 'dropped';
  progress_mode: string;
  progress_current: number | string | null;
  progress_target: number | string | null;
  meta: Record<string, unknown>;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface Project {
  id: number;
  area_id: number;
  goal_id: number | null;
  title: string;
  description: string;
  status: 'idea' | 'active' | 'paused' | 'done' | 'dropped';
  start_date: string | null;
  target_date: string | null;
  meta: Record<string, unknown>;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface Commitment {
  id: number;
  kind: CommitmentKind;
  title: string;
  notes: string;
  area_id: number;
  goal_id: number | null;
  project_id: number | null;
  status: CommitmentStatus;
  /** Importance 1–4 (O3); quadrant is derived, never stored. */
  importance: number;
  urgency: number;
  priority_score: number;
  quadrant: Quadrant;
  due_at: string | null;
  due_date: string | null;
  scheduled_date: string | null;
  scheduled_time: string | null;
  estimate_minutes: number | null;
  recurrence_rrule: string | null;
  recurrence_tz: string | null;
  recurrence_until: string | null;
  habit_target_count: number | null;
  habit_unit: string | null;
  parent_id: number | null;
  completed_at: string | null;
  is_recurring: boolean;
  overdue: boolean;
  meta: Record<string, unknown>;
  source: string;
  external_id: string | null;
  deleted_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface CommitmentPage {
  commitments: Commitment[];
  next_cursor: string | null;
}

export interface CommitmentLog {
  id: number;
  commitment_id: number;
  occurrence_date: string;
  status: LogStatus;
  quantity: number | null;
  note: string | null;
  created_at: string;
}

export interface Tag {
  id: number;
  name: string;
  color: string | null;
}

export interface HabitAdherence {
  id: number;
  title: string;
  unit: string | null;
  target_per_occurrence: number;
  expected: number;
  done: number;
  adherence: number | null;
  streak: number;
  skips: { date: string; reason: string | null }[];
  quantity_total: number;
}

export interface HabitAdherenceReport {
  from: string;
  to: string;
  habits: HabitAdherence[];
}

export interface BoardView {
  columns: Record<string, Commitment[]>;
  statuses: string[];
}

export interface CalendarView {
  from: string;
  to: string;
  items: Commitment[];
}

/** Read-time union of study deadlines (D12): never copied into life.db. */
export interface StudyItem {
  id: string;
  ref_type: 'assignment' | 'study_entry';
  ref_id: number;
  title: string;
  course_code: string | null;
  course_name: string | null;
  due_at: string | null;
  due_date: string | null;
  completed: boolean;
  status: string;
  source: 'study';
}

export interface DeadlineItem {
  source: 'plan' | 'study';
  id: number | string;
  title: string;
  due_date: string | null;
  kind: string;
}

export interface AppNotification {
  id: number;
  channel: 'inapp' | 'email';
  status: string;
  title: string;
  body: string;
  due_at: string | null;
  commitment_id: number | null;
  created_at: string;
  sent_at: string | null;
}

export interface PendingBlock {
  status: 'pending';
  note: string;
}

/** Today aggregates: each block is loaded in isolation and may carry an error. */
export interface TodayEventsBlock {
  events: CalendarEvent[];
}

export interface TodayJournalBlock {
  written: boolean;
  date: string;
  word_count?: number;
  mood?: string | null;
  energy?: string | null;
  wins?: string[];
  gratitude?: string[];
}

export interface TodayMoneyBlock {
  month: string;
  spent_minor: number;
  budget_minor: number;
  net_worth_minor: number;
  currency: string;
  uncategorized: number;
}

export interface TodayBodyBlock {
  date: string;
  weight_kg: number | null;
  sleep_hours: number | null;
  mood: number | null;
  energy: number | null;
  steps: number | null;
  resting_hr: number | null;
  hrv: number | null;
  workouts: BodySummary['workouts'];
  nutrition: BodySummary['nutrition'];
}

export interface TodayPayload {
  date: string;
  plan: { date: string; overdue: Commitment[]; today: Commitment[] } | { error: string };
  overdue: Commitment[];
  today: Commitment[];
  habits: HabitAdherenceReport | { error: string };
  deadlines: DeadlineItem[] | { error: string };
  inbox_count: number | { error: string };
  study: { items: StudyItem[] } | { error: string };
  notifications: AppNotification[] | { error: string };
  events: CalendarEvent[] | { error: string };
  body: TodayBodyBlock | { error: string };
  money: TodayMoneyBlock | { error: string };
  journal: TodayJournalBlock | { error: string };
}

/**
 * GET /review/weekly read model. Every domain section may be replaced by
 * `{ error: string }` when that domain fails or is disabled — never assume a
 * section is present or well-formed.
 */
export interface WeeklyReview {
  week_start: string;
  week_end: string;
  goals: Goal[] | { error: string };
  projects: Project[] | { error: string };
  habit_adherence: HabitAdherenceReport | { error: string };
  what_got_done:
    | { id: number; title: string; kind: string; completed_at: string }[]
    | { error: string };
  stale_projects: { id: number; title: string }[] | { error: string };
  study: { items: StudyItem[] } | { error: string };
  journal_days?:
    | {
        days_written: number;
        wins?: { date: string; text: string }[];
        gratitude?: { date: string; text: string }[];
        highlight?: { date: string; text: string }[];
      }
    | { error: string };
  reading?:
    | {
        planned: number;
        finished: { id: number; title: string; rating: number | null }[];
        in_progress: { id: number; title: string; progress_pct: number | null }[];
      }
    | { error: string };
  life_alerts?:
    | {
        birthdays: BirthdayAlert[];
        documents: ExpiringDocument[];
        maintenance: DueMaintenanceRule[];
      }
    | { error: string };
  sleep_mood?: Record<string, { avg: number | null; days: number }> | { error: string };
  spend_vs_budget?:
    | {
        month: string;
        income_minor: number;
        expense_minor: number;
        by_category: unknown;
        budgets: unknown;
      }
    | { error: string };
  net_worth_delta?:
    | {
        from: string;
        to: string;
        currency: string;
        from_minor: number;
        to_minor: number;
        delta_minor: number;
        accounts: unknown[];
      }
    | { error: string };
  workouts?:
    | {
        count: number;
        duration_min: number;
        distance_m: number;
        training_load: number;
        by_kind: BodyWorkoutByKind[];
      }
    | { error: string };
  satisfaction: { status: string; prompt: string; journal_days?: number };
  [key: string]: unknown;
}

export interface ModuleToggle {
  name: string;
  enabled: boolean;
}

// ---------------------------------------------------------------------------
// Life OS (design/10) — Time: calendars, events and time entries.
// ---------------------------------------------------------------------------

export interface TimeCalendar {
  id: number;
  name: string;
  kind: string;
  source: string;
  external_id: string | null;
  color: string | null;
  writeable: boolean;
  enabled: boolean;
  sync_cursor: string | null;
  last_sync_at: string | null;
  push_target: string | null;
  created_at: string;
  updated_at: string;
}

export interface CalendarEvent {
  id: number;
  calendar_id: number;
  uid: string;
  title: string;
  description: string | null;
  location: string | null;
  start_at: string | null;
  end_at: string | null;
  all_day: boolean;
  start_date: string | null;
  end_date: string | null;
  tz: string | null;
  status: string;
  source: string;
  meta: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

/** Read-only T7 daily-plan suggestion (design/10 §10.8). */
export interface PlanSuggestion {
  commitment_id: number;
  title: string;
  estimate_minutes: number;
  due_date: string | null;
  priority_score: number;
  slot: { start_at: string; end_at: string; minutes: number } | null;
  reason: 'overdue' | 'due today' | 'scheduled' | string;
}

export interface PlanSuggestionResponse {
  date: string;
  slots: { start_at: string; end_at: string; minutes: number }[];
  suggestions: PlanSuggestion[];
}

/** One entry in a shared month-grid cell (a calendar event or a commitment). */
export interface MonthGridItem {
  id: string | number;
  day: string;
  label: string;
  meta?: string;
  accent?: string;
}

export interface CalendarEventInput {
  calendar_id: number;
  title: string;
  description?: string | null;
  location?: string | null;
  start_at?: string | null;
  end_at?: string | null;
  all_day?: boolean;
  start_date?: string | null;
  end_date?: string | null;
}

export interface CalendarSyncResult {
  status: string;
  added: number;
  updated: number;
  removed: number;
}

export interface AgendaDay {
  date: string;
  events: CalendarEvent[];
}

export interface AgendaPayload {
  date: string;
  days: AgendaDay[];
}

export interface FreeSlot {
  start_at: string;
  end_at: string;
  minutes: number;
}

export interface TimeEntry {
  id: number;
  commitment_id: number | null;
  project_id: number | null;
  title: string;
  started_at: string;
  ended_at: string | null;
  duration_min: number | null;
  note: string | null;
  source: string;
  created_at: string;
  updated_at: string;
}

export interface TimeEntryInput {
  title: string;
  commitment_id?: number | null;
  project_id?: number | null;
  started_at?: string;
  ended_at?: string | null;
  duration_min?: number | null;
  note?: string | null;
}

export type SummaryGroup = 'day' | 'project' | 'area';

export interface TimeSummaryRow {
  key: string;
  minutes: number;
  manual_minutes: number;
  derived_minutes: number;
}

export interface TimeSummary {
  from: string;
  to: string;
  group_by: SummaryGroup;
  rows: TimeSummaryRow[];
  total_minutes: number;
}

// ---------------------------------------------------------------------------
// Life OS (design/10) — Money: integer minor units, ISO-4217 currencies.
// Amounts are always minor units (CZK 1234.56 = 123456); the UI divides by 100.
// ---------------------------------------------------------------------------

export type MoneyAccountKind =
  | 'checking'
  | 'savings'
  | 'cash'
  | 'credit'
  | 'investment'
  | 'other';

export interface MoneyAccount {
  id: number;
  name: string;
  kind: MoneyAccountKind | string;
  institution: string | null;
  currency: string;
  iban_last4: string | null;
  opening_balance_minor: number;
  archived_at: string | null;
  source: string;
  meta: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface MoneyAccountInput {
  name: string;
  kind?: MoneyAccountKind;
  institution?: string | null;
  currency?: string;
  iban_last4?: string | null;
  opening_balance_minor?: number;
}

export interface MoneyBalance {
  id: number;
  account_id: number;
  as_of_date: string;
  balance_minor: number;
  currency: string;
  note: string | null;
  source: string;
  created_at: string;
}

export interface MoneyBalanceInput {
  account_id: number;
  as_of_date: string;
  balance_minor: number;
  currency?: string;
  note?: string | null;
}

export interface MoneyCategory {
  id: number;
  name: string;
  parent_id: number | null;
  kind: 'expense' | 'income' | 'transfer' | string;
  color: string | null;
  archived_at: string | null;
}

export interface MoneyCategoryInput {
  name: string;
  parent_id?: number | null;
  kind?: MoneyCategory['kind'];
  color?: string | null;
}

export interface MoneyTransaction {
  id: number;
  account_id: number;
  posted_at: string;
  amount_minor: number;
  currency: string;
  description: string;
  counterparty: string | null;
  category_id: number | null;
  transfer_group_id: string | null;
  source: string;
  imported_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface MoneyTransactionInput {
  account_id: number;
  posted_at?: string;
  amount_minor: number;
  currency?: string;
  description?: string;
  counterparty?: string | null;
  category_id?: number | null;
}

export interface MoneyImportBatch {
  id: number;
  account_id: number | null;
  profile_id: number | null;
  filename: string;
  row_count: number;
  inserted: number;
  skipped_duplicate: number;
  skipped_invalid: number;
  error_json: unknown;
  created_at: string;
}

export interface MoneyImportProfile {
  id: number;
  account_id: number | null;
  name: string;
  delimiter: string;
  encoding: string;
  date_format: string;
  decimal_sep: string;
  invert_amount: boolean;
  skip_rows: number;
  column_map_json: Record<string, unknown>;
  enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface MoneyRule {
  id: number;
  priority: number;
  match_field: string;
  match_op: string;
  match_value: string;
  set_category_id: number | null;
  set_tags_json: string[] | Record<string, unknown>;
  enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface MoneyBudget {
  id: number;
  category_id: number;
  period: string;
  amount_minor: number;
  currency: string;
  start_date: string | null;
  end_date: string | null;
  rollover: boolean;
  created_at: string;
  updated_at: string;
}

export interface MoneyBudgetInput {
  category_id: number;
  period: string;
  amount_minor: number;
  currency?: string;
  start_date?: string | null;
  end_date?: string | null;
  rollover?: boolean;
}

/** One `by_category` row from GET /money/overview. */
export interface MoneyCategorySpend {
  category_id: number | null;
  name?: string | null;
  category_name?: string | null;
  amount_minor?: number;
  spent_minor?: number;
  expense_minor?: number;
  budget_minor?: number | null;
}

/** One `budgets` row from GET /money/overview (budget + actual spend). */
export interface MoneyBudgetStatus {
  category_id: number | null;
  name?: string | null;
  category_name?: string | null;
  category?: string | null;
  period?: string;
  amount_minor?: number;
  budget_minor?: number;
  spent_minor?: number;
  actual_minor?: number;
  expense_minor?: number;
  currency?: string;
}

export interface MoneyOverview {
  month: string;
  income_minor: number;
  expense_minor: number;
  net_minor: number;
  by_category: MoneyCategorySpend[];
  budgets: MoneyBudgetStatus[];
}

export interface MoneyNetWorth {
  total_minor: number;
  currency: string;
  as_of: string | null;
  accounts: {
    account_id?: number;
    name?: string;
    balance_minor: number;
    currency?: string;
    as_of_date?: string | null;
  }[];
}

export interface MoneyRecurring {
  id: number;
  account_id: number | null;
  merchant_key: string;
  cadence: string;
  amount_minor_avg: number;
  next_expected_at: string | null;
  last_seen_at: string | null;
  category_id: number | null;
  status: string;
  confidence: number | null;
  created_at?: string;
  updated_at?: string;
}

export interface MoneyDriftRow {
  category_id?: number | null;
  name?: string | null;
  category_name?: string | null;
  current_minor?: number;
  previous_minor?: number;
  delta_minor?: number;
  change_minor?: number;
  percent?: number | null;
}

export interface MoneyMover {
  description?: string | null;
  merchant?: string | null;
  name?: string | null;
  category_id?: number | null;
  amount_minor?: number;
  delta_minor?: number;
  posted_at?: string | null;
}

export interface MoneyInsights {
  burn_rate_minor: number;
  projected_month_end_minor: number;
  category_drift: MoneyDriftRow[];
  top_movers: MoneyMover[];
}

// ---------------------------------------------------------------------------
// Life OS (design/10) — Body: measurements, workouts and nutrition.
// Kinds are vocabulary-driven on the server; string unions cover the seeded
// kinds without preventing custom ones coming from /system/vocabularies.
// ---------------------------------------------------------------------------

export type BodyMeasurementKind =
  | 'weight_kg'
  | 'sleep_hours'
  | 'mood'
  | 'energy'
  | 'steps'
  | 'resting_hr'
  | 'hrv'
  | 'blood_pressure'
  | (string & {});

export type BodyWorkoutKind =
  | 'judo'
  | 'run'
  | 'bike'
  | 'swim'
  | 'strength'
  | 'walk'
  | 'other'
  | (string & {});

export type BodyMeal = 'breakfast' | 'lunch' | 'dinner' | 'snack' | 'other' | (string & {});

export type BodyMetadata = Record<string, unknown>;

/** One row from GET /body/measurements. `value_text` carries non-numeric kinds. */
export interface BodyMeasurement {
  id: number;
  kind: BodyMeasurementKind;
  value_num: number | null;
  value_text: string | null;
  unit: string | null;
  recorded_at: string;
  recorded_date: string;
  note: string | null;
  meta: BodyMetadata;
  source: string;
  external_id: string | null;
}

export interface BodyMeasurementInput {
  kind: BodyMeasurementKind;
  value_num?: number | null;
  value_text?: string | null;
  unit?: string | null;
  recorded_at?: string;
  recorded_date?: string;
  note?: string | null;
  meta?: BodyMetadata;
  source?: string;
  external_id?: string | null;
}

export interface BodyMeasurementBulkResult {
  measurements: BodyMeasurement[];
  inserted: number;
  duplicates: number;
}

/** One metric block from GET /body/summary. */
export interface BodyMetricStat {
  latest: number | null;
  avg: number | null;
  unit: string | null;
  count?: number | null;
}

export interface BodySummaryMeasurements {
  weight_kg?: BodyMetricStat;
  sleep_hours?: BodyMetricStat;
  mood?: BodyMetricStat;
  energy?: BodyMetricStat;
  steps?: BodyMetricStat;
  resting_hr?: BodyMetricStat;
  hrv?: BodyMetricStat;
  [kind: string]: BodyMetricStat | undefined;
}

export interface BodyWorkoutByKind {
  kind: BodyWorkoutKind;
  count: number;
  duration_min?: number;
  distance_m?: number;
  training_load?: number;
}

export type BodySummaryPeriod = 'day' | 'week' | 'month';

export interface BodySummary {
  period: BodySummaryPeriod;
  from: string;
  to: string;
  measurements: BodySummaryMeasurements;
  workouts: {
    count: number;
    duration_min: number;
    distance_m: number;
    training_load: number;
    by_kind: BodyWorkoutByKind[];
  };
  nutrition: {
    kcal: number;
    protein_g: number;
    carbs_g: number;
    fat_g: number;
    entries: number;
  };
}

/** `pr` is the API projection of the schema's pr_json column. */
export type BodyPr = string[] | BodyMetadata | null;

export interface BodyWorkout {
  id: number;
  kind: BodyWorkoutKind;
  title: string;
  started_at: string;
  ended_at: string | null;
  duration_min: number | null;
  distance_m: number | null;
  avg_hr: number | null;
  max_hr: number | null;
  calories: number | null;
  rpe: number | null;
  training_load: number | null;
  plan_ref: string | null;
  pr: BodyPr;
  notes: string | null;
  meta: BodyMetadata;
  source: string;
}

export interface BodyWorkoutInput {
  kind?: BodyWorkoutKind;
  title: string;
  started_at?: string;
  ended_at?: string | null;
  duration_min?: number | null;
  distance_m?: number | null;
  avg_hr?: number | null;
  max_hr?: number | null;
  calories?: number | null;
  rpe?: number | null;
  training_load?: number | null;
  plan_ref?: string | null;
  pr?: BodyPr;
  notes?: string | null;
  meta?: BodyMetadata;
}

export interface BodyNutritionEntry {
  id: number;
  eaten_at: string;
  meal: BodyMeal;
  description: string;
  quantity_g: number | null;
  kcal: number | null;
  protein_g: number | null;
  carbs_g: number | null;
  fat_g: number | null;
  food_ref: string | null;
  meta: BodyMetadata;
  source: string;
}

export interface BodyNutritionInput {
  eaten_at?: string;
  meal?: BodyMeal;
  description: string;
  quantity_g?: number | null;
  kcal?: number | null;
  protein_g?: number | null;
  carbs_g?: number | null;
  fat_g?: number | null;
  food_ref?: string | null;
  meta?: BodyMetadata;
}

/** One row from GET /body/foods/search (offline food_cache). */
export interface BodyFood {
  ref: string;
  name: string;
  brand: string | null;
  kcal_100g: number | null;
  protein_100g: number | null;
  carbs_100g: number | null;
  fat_100g: number | null;
}

// ---------------------------------------------------------------------------
// Life OS (design/10) — Mind: journal index, reading queue, learning tracks.
// The markdown file stays canonical for journal content; the API serves only
// indexed metadata plus an on-demand content read.
// ---------------------------------------------------------------------------

export type ReadingKind = 'book' | 'paper' | 'course' | 'podcast' | 'other' | (string & {});
export type ReadingStatus = 'planned' | 'reading' | 'finished' | 'abandoned' | (string & {});
export type LearningDomain = 'language' | 'cert' | 'math' | 'quantum' | 'other' | (string & {});
export type LearningStatus = 'active' | 'paused' | 'done' | (string & {});

/** Frontmatter is plain YAML data; unknown keys are tolerated. */
export type JournalFrontmatter = Record<string, string | string[] | number | null | undefined>;

/** One row from GET /mind/journal — metadata only, never the markdown body. */
export interface JournalEntry {
  date: string;
  title: string;
  path: string;
  word_count: number;
  mood: number | string | null;
  energy: number | string | null;
  wins: string[];
  gratitude: string[];
  highlight: string | null;
  tags: string[];
}

/** GET /mind/journal/:date — `content` is the raw markdown from the vault. */
export interface JournalDetail {
  date: string;
  written: boolean;
  title: string;
  path: string;
  word_count: number;
  frontmatter: JournalFrontmatter;
  content: string | null;
}

export interface JournalReindexResult {
  indexed: number;
  removed: number;
  warnings: string[];
}

export interface ReadingItem {
  id: number;
  kind: ReadingKind;
  title: string;
  creator: string | null;
  status: ReadingStatus;
  started_on: string | null;
  finished_on: string | null;
  rating: number | null;
  notes: string | null;
  quotes: string | null;
  progress_pct: number | null;
  external_ref: string | null;
  meta: Record<string, unknown>;
  source: string;
}

export interface ReadingItemInput {
  kind?: ReadingKind;
  title: string;
  creator?: string | null;
  status?: ReadingStatus;
  started_on?: string | null;
  finished_on?: string | null;
  rating?: number | null;
  notes?: string | null;
  quotes?: string | null;
  progress_pct?: number | null;
  external_ref?: string | null;
  meta?: Record<string, unknown>;
  source?: string;
}

export interface LearningTrack {
  id: number;
  name: string;
  domain: LearningDomain;
  deck_id: number | null;
  area_id: number | null;
  status: LearningStatus;
  notes: string | null;
  target_date: string | null;
  deck_name: string | null;
  meta: Record<string, unknown>;
}

export interface LearningTrackInput {
  name: string;
  domain?: LearningDomain;
  deck_id?: number | null;
  area_id?: number | null;
  status?: LearningStatus;
  notes?: string | null;
  target_date?: string | null;
  meta?: Record<string, unknown>;
}

// ---------------------------------------------------------------------------
// Life OS (design/10) — Life: people, documents, inventory and maintenance.
// Vocabulary values are pass-through strings: the seeded values are listed in
// src/lib/life.ts, but free text (e.g. a custom relation) is allowed by the API.
// Prices are INTEGER minor units, same rule as Money.
// ---------------------------------------------------------------------------

export type ContactRelation = 'family' | 'friend' | 'colleague' | (string & {});
export type DocumentKind =
  | 'id'
  | 'passport'
  | 'insurance'
  | 'contract'
  | 'warranty'
  | 'other'
  | (string & {});
export type InteractionKind = 'call' | 'meet' | 'message' | 'other' | (string & {});
export type MaintenanceTargetType =
  | 'inventory'
  | 'vehicle'
  | 'home'
  | 'account'
  | 'other'
  | (string & {});

export interface Contact {
  id: number;
  name: string;
  relation: ContactRelation;
  birthday: string | null;
  phone: string | null;
  email: string | null;
  notes: string | null;
  gift_ideas: string | null;
  last_contact_on: string | null;
  contact_cadence_days: number | null;
  source: string;
  external_id: string | null;
  meta: Record<string, unknown>;
  /** Server-derived from cadence and last_contact_on. */
  overdue_contact: boolean;
}

export interface ContactInput {
  name: string;
  relation?: ContactRelation | null;
  birthday?: string | null;
  phone?: string | null;
  email?: string | null;
  notes?: string | null;
  gift_ideas?: string | null;
  last_contact_on?: string | null;
  contact_cadence_days?: number | null;
}

export interface Interaction {
  id: number;
  contact_id: number;
  occurred_on: string;
  kind: InteractionKind;
  note: string | null;
  created_at: string;
}

export interface InteractionInput {
  occurred_on?: string;
  kind?: InteractionKind;
  note?: string | null;
}

/** One row from GET /life/birthdays?days=14. */
export interface BirthdayAlert {
  contact_id: number;
  name: string;
  birthday: string | null;
  date: string;
  days_away: number;
  age: number | null;
}

export interface Document {
  id: number;
  kind: DocumentKind;
  title: string;
  issuer: string | null;
  issued_on: string | null;
  expires_on: string | null;
  reference: string | null;
  file_path: string | null;
  notes: string | null;
  meta: Record<string, unknown>;
}

export interface DocumentInput {
  kind?: DocumentKind;
  title: string;
  issuer?: string | null;
  issued_on?: string | null;
  expires_on?: string | null;
  reference?: string | null;
  file_path?: string | null;
  notes?: string | null;
  meta?: Record<string, unknown>;
}

/** One row from GET /life/documents/expiring?days=14. */
export interface ExpiringDocument {
  id: number;
  title: string;
  kind: DocumentKind;
  expires_on: string;
  days_away: number;
}

export interface InventoryItem {
  id: number;
  name: string;
  category: string | null;
  location: string | null;
  serial: string | null;
  purchased_on: string | null;
  price_minor: number | null;
  currency: string;
  warranty_until: string | null;
  document_id: number | null;
  notes: string | null;
  meta: Record<string, unknown>;
}

export interface InventoryItemInput {
  name: string;
  category?: string | null;
  location?: string | null;
  serial?: string | null;
  purchased_on?: string | null;
  price_minor?: number | null;
  currency?: string;
  warranty_until?: string | null;
  document_id?: number | null;
  notes?: string | null;
  meta?: Record<string, unknown>;
}

export interface MaintenanceRule {
  id: number;
  target_type: MaintenanceTargetType;
  target_id: number | null;
  title: string;
  interval_days: number;
  last_done_on: string | null;
  next_due_on: string | null;
  notes: string | null;
  enabled: boolean;
  meta: Record<string, unknown>;
}

export interface MaintenanceRuleInput {
  target_type?: MaintenanceTargetType;
  target_id?: number | null;
  title: string;
  interval_days: number;
  last_done_on?: string | null;
  notes?: string | null;
  enabled?: boolean;
  meta?: Record<string, unknown>;
}

/** One row from GET /life/maintenance/due?days=14. */
export interface DueMaintenanceRule {
  id: number;
  title: string;
  target_type: MaintenanceTargetType;
  target_id: number | null;
  next_due_on: string;
  days_away: number;
}

// -- Ego Jinpachi (design/11) ----------------------------------------------

export type EgoTone = 'full' | 'firm' | 'supportive';
export type EgoChannel = 'web' | 'telegram';
export type EgoNudgeStatus = 'pending' | 'sent' | 'failed' | 'skipped';

export interface EgoFinding {
  severity: number;
  kind: string;
  title: string;
  detail: string;
  commitment_id?: number;
  goal_id?: number;
  study_id?: string;
}

export interface EgoQuietHours {
  start: string;
  end: string;
  active: boolean;
}

export interface EgoStatus {
  enabled: boolean;
  tone: EgoTone;
  gemini_configured: boolean;
  gemini_model: string;
  telegram_configured: boolean;
  quiet_hours: EgoQuietHours;
  min_gap_minutes: number;
  nudges_today: number;
  last_nudge_at: string | null;
  web_message_count: number;
}

export interface EgoMessage {
  id: number;
  conversation_id: number;
  role: 'user' | 'assistant' | 'system';
  content: string;
  meta: Record<string, unknown>;
  created_at: string;
}

export interface EgoMessageList {
  channel: string;
  external_id: string;
  messages: EgoMessage[];
}

export interface EgoChatResult {
  reply: string;
  conversation_id: number;
  channel: string;
  degraded: boolean;
  delivered: boolean | null;
  delivery_error: string | null;
  context_summary: string;
}

export interface EgoScanResult {
  date: string;
  findings: EgoFinding[];
  severity: number;
  quiet_hours: EgoQuietHours;
  cooldown_minutes_remaining: number;
  eligible: boolean;
}

export interface EgoNudge {
  id: number;
  kind: string;
  severity: number;
  dedupe_key: string;
  message: string;
  context: Record<string, unknown>;
  channel: string;
  status: EgoNudgeStatus;
  error: string | null;
  sent_at: string | null;
  created_at: string;
}

export interface EgoNudgeList {
  nudges: EgoNudge[];
}

export interface EgoNudgeResult {
  status: string;
  reason: string | null;
  delivered?: boolean;
  degraded?: boolean;
  findings: EgoFinding[];
  severity: number;
  nudge?: EgoNudge;
  channel?: string;
}

export interface EgoTelegramTestResult {
  status: string;
  reason?: string;
  error?: string;
  chunks?: number;
  message_ids?: number[];
}
