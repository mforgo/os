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
}

export interface CardPage {
  cards: Card[];
  next_cursor: string | null;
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
}

export interface ReviewPage {
  reviews: Review[];
  next_cursor: string | null;
}

export interface ReviewResult {
  card_id: number;
  rating: number;
  duration_ms: number;
  delta_t_days: number;
  updated_state: CardState;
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
}

export interface ImportJob {
  job_id: string;
  status: string;
  kind: string;
  summary: Record<string, unknown>;
  recorded_at: string;
}

export interface ApkgImportResult {
  status: string;
  job_id: string;
  merged: Record<string, number>;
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

// -- math skill tree (design/09 §8) ----------------------------------------

export type SkillStatus = 'mastered' | 'available' | 'locked';
export type SkillKind = 'concept' | 'skill' | 'checkpoint';
export type SkillCheckpointStatus = 'not-attempted' | 'passed' | 'failed';

export interface SkillGate {
  min_solved: number | null;
  min_stars: number | null;
  checkpoint: string | null;
}

export interface SkillSource {
  ref?: string;
  lecture?: number | string;
  items?: string[];
  [key: string]: unknown;
}

export type SkillSolutionProvenance =
  | 'official'
  | 'official-hint'
  | 'official-answer'
  | 'authored'
  | '';

export interface SkillProblem {
  id: string;
  stars: number;
  solved: boolean;
  solved_at: string | null;
  statement: string;
  solution: string;
  solution_provenance: SkillSolutionProvenance;
  solution_source: string;
}

export interface SkillProgress {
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
  kind: SkillKind;
  prereq: string[];
  unlock: string[];
  gate: SkillGate;
  sources: SkillSource[];
  problems: SkillProblem[];
  status: SkillStatus;
  progress: SkillProgress;
}

export interface SkillEdge {
  source: string;
  target: string;
}

export interface SkillBranch {
  id: string;
  title: string;
  description: string;
  data_version: number;
  synced_at: string;
  node_count: number;
  counts: {
    mastered: number;
    available: number;
    locked: number;
  };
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

export interface SkillTree {
  branches: SkillBranch[];
  nodes: SkillNode[];
  edges: SkillEdge[];
  summary: SkillSummary;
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
  events: PendingBlock;
  body: PendingBlock;
  money: PendingBlock;
  journal: PendingBlock;
}

export interface WeeklyReview {
  week_start: string;
  week_end: string;
  goals: Goal[] | { error: string };
  projects: Project[] | { error: string };
  habit_adherence: HabitAdherenceReport | { error: string };
  what_got_done: { id: number; title: string; kind: string; completed_at: string }[];
  stale_projects: { id: number; title: string }[];
  study: { items: StudyItem[] } | { error: string };
  satisfaction: { status: string; prompt: string };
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
