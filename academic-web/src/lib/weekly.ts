/**
 * Pure helpers for the read-only weekly review (design/10 §10.15 and §10.24).
 *
 * The backend isolates each domain section: a failing section is replaced by
 * `{ error: string }` instead of breaking the whole payload. Everything here
 * treats the payload as untrusted, so the view can render whatever survived.
 */

export const UNAVAILABLE = 'Unavailable · Nedostupné';

/** True only for a plain `{ error: string }` object (arrays are data). */
export function isErrorSection(value: unknown): value is { error: string } {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return false;
  return (
    Object.prototype.hasOwnProperty.call(value, 'error') &&
    typeof (value as { error?: unknown }).error === 'string'
  );
}

/** Error message for a failed section, or null for usable data. */
export function sectionError(value: unknown): string | null {
  if (!isErrorSection(value)) return null;
  return value.error.trim() || UNAVAILABLE;
}

/** Returns the section payload, or null when missing or error-shaped. */
export function sectionData<T>(value: unknown): T | null {
  if (value === null || value === undefined || isErrorSection(value)) return null;
  return value as T;
}

/** Small inline note used for unavailable sections. */
export function unavailableNote(value: unknown): string {
  return sectionError(value) ?? UNAVAILABLE;
}

export function asArray<T = unknown>(value: unknown): T[] {
  return Array.isArray(value) ? (value as T[]) : [];
}

export function asRecord(value: unknown): Record<string, unknown> | null {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return null;
  return value as Record<string, unknown>;
}

export function asNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

export function countOf(value: unknown): number {
  return asArray(value).length;
}

/** `16. 11. – 22. 11. 2026` (or `… 2026 – … 2027` across years). */
export function weekLabel(start: unknown, end: unknown): string {
  const parts = (value: unknown): string[] | null => {
    if (typeof value !== 'string') return null;
    const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
    return match ? [match[1], match[2], match[3]] : null;
  };
  const from = parts(start);
  const to = parts(end);
  if (!from || !to) return '—';
  const day = (value: string): number => Number(value);
  const left = `${day(from[2])}. ${day(from[1])}.`;
  const right = `${day(to[2])}. ${day(to[1])}. ${to[0]}`;
  return from[0] === to[0] ? `${left} – ${right}` : `${left} ${from[0]} – ${right}`;
}

const KIND_LABELS: Record<string, string> = {
  task: 'Úkol · Task',
  habit: 'Návyk · Habit',
  deadline: 'Termín · Deadline',
  chore: 'Povinnost · Chore',
  renewal: 'Obnovení · Renewal',
  errand: 'Vyřízení · Errand',
  study: 'Studium · Study',
  goal: 'Cíl · Goal',
  project: 'Projekt · Project',
};

/** Mixed Czech/English kind label; unknown server values pass through. */
export function kindLabel(kind: unknown): string {
  if (typeof kind !== 'string' || !kind) return '—';
  return KIND_LABELS[kind] ?? kind;
}

/** `17. 11. 12:30` for ISO timestamps; tolerant of missing time or junk. */
export function completedAtLabel(value: unknown): string {
  if (typeof value !== 'string') return '—';
  const match = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?/.exec(value);
  if (!match) return value;
  return match[4] && match[5]
    ? `${match[3]}. ${match[2]}. ${match[4]}:${match[5]}`
    : `${match[3]}. ${match[2]}. ${match[1]}`;
}

export interface HabitSummary {
  habits: number;
  done: number;
  expected: number;
  adherence: number | null;
}

/** Compact adherence summary that ignores malformed habit rows. */
export function habitSummary(report: unknown): HabitSummary {
  const habits = asArray<Record<string, unknown>>(asRecord(report)?.habits);
  let done = 0;
  let expected = 0;
  let adherenceTotal = 0;
  let adherenceCount = 0;
  for (const habit of habits) {
    const habitDone = asNumber(habit.done);
    const habitExpected = asNumber(habit.expected);
    const adherence = asNumber(habit.adherence);
    if (habitDone !== null) done += habitDone;
    if (habitExpected !== null) expected += habitExpected;
    if (adherence !== null) {
      adherenceTotal += adherence;
      adherenceCount += 1;
    }
  }
  return {
    habits: habits.length,
    done,
    expected,
    adherence: adherenceCount > 0 ? adherenceTotal / adherenceCount : null,
  };
}

/** Total number of items across the three life-alert buckets. */
export function lifeAlertCount(alerts: unknown): number {
  const record = asRecord(alerts);
  if (!record) return 0;
  return countOf(record.birthdays) + countOf(record.documents) + countOf(record.maintenance);
}

/** `7.4 · 5d` for a sleep/mood metric bucket; `—` when absent. */
export function metricLabel(value: unknown): string {
  const record = asRecord(value);
  const avg = asNumber(record?.avg);
  if (avg === null) return '—';
  const days = asNumber(record?.days);
  return days === null ? avg.toFixed(1) : `${avg.toFixed(1)} · ${days}d`;
}

/** Name/title from a loosely shaped alert row. */
export function alertName(value: unknown): string {
  const record = asRecord(value);
  const name = record?.name ?? record?.title;
  return typeof name === 'string' && name.trim() ? name : '—';
}
