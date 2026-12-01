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

export interface RecodexStatus {
  status: string;
  last_synced: string | null;
}

export interface RecodexSyncResult {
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
