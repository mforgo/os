import { toDayKey } from './format';
import type { CalendarEvent, TimeEntry } from './types';

/** Parse a local YYYY-MM-DD key without the UTC drift of `new Date(day)`. */
function parseDay(day: string): Date {
  const [year, month, date] = day.split('-').map(Number);
  if (!year || !month || !date) return new Date();
  return new Date(year, month - 1, date);
}

/** Add days to a local day key (Europe/Prague semantics, no UTC shifting). */
export function addDays(day: string, amount: number): string {
  const date = parseDay(day);
  date.setDate(date.getDate() + amount);
  return toDayKey(date);
}

/** Monday-based start of the week containing `day`. */
export function weekStart(day: string): string {
  const date = parseDay(day);
  date.setDate(date.getDate() - ((date.getDay() + 6) % 7));
  return toDayKey(date);
}

function pad2(value: number): string {
  return String(value).padStart(2, '0');
}

/** YYYY-MM key of the month containing `day`. */
export function monthKey(day: string): string {
  return day.slice(0, 7);
}

/** Monday-anchored 6×7 grid of day keys covering the month of `anchor`. */
export function monthGrid(anchor: string): { day: string; inMonth: boolean }[] {
  const [year, month] = anchor.split('-').map(Number);
  if (!year || !month || month < 1 || month > 12) return [];
  const first = `${year}-${pad2(month)}-01`;
  const start = weekStart(first);
  const key = monthKey(first);
  return Array.from({ length: 42 }, (_, index) => {
    const day = addDays(start, index);
    return { day, inMonth: monthKey(day) === key };
  });
}

/** Shift a day key by whole months, clamping to the target month's length. */
export function addMonths(anchor: string, delta: number): string {
  const [year, month, date] = anchor.split('-').map(Number);
  if (!year || !month || !date) return anchor;
  const total = year * 12 + (month - 1) + delta;
  const targetYear = Math.floor(total / 12);
  const targetMonth = ((total % 12) + 12) % 12 + 1;
  const maxDay = new Date(targetYear, targetMonth, 0).getDate();
  return `${targetYear}-${pad2(targetMonth)}-${pad2(Math.min(date, maxDay))}`;
}

/** Compact human duration for time summaries: "45 min", "2 h", "2 h 15 min". */
export function formatMinutes(minutes: number | null | undefined): string {
  if (minutes === null || minutes === undefined || !Number.isFinite(minutes)) return '—';
  const rounded = Math.round(minutes);
  if (rounded < 60) return `${rounded} min`;
  const hours = Math.floor(rounded / 60);
  const rest = rounded % 60;
  return rest === 0 ? `${hours} h` : `${hours} h ${rest} min`;
}

/** Local 24-hour clock label for an ISO timestamp. */
export function formatClock(value: string | null | undefined): string {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return new Intl.DateTimeFormat(undefined, {
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).format(date);
}

/** Event time label, with all-day events collapsed to one line. */
export function eventTime(event: CalendarEvent): string {
  if (event.all_day) return 'Celý den · All day';
  return `${formatClock(event.start_at)}–${formatClock(event.end_at)}`;
}

/** Elapsed stopwatch display: HH:MM:SS. */
export function elapsedClock(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = total % 60;
  return [hours, minutes, seconds].map((value) => String(value).padStart(2, '0')).join(':');
}

/** Use a stored duration when present, otherwise derive it from timestamps. */
export function entryMinutes(entry: TimeEntry): number {
  if (typeof entry.duration_min === 'number' && Number.isFinite(entry.duration_min)) {
    return Math.max(0, Math.round(entry.duration_min));
  }
  if (!entry.started_at || !entry.ended_at) return 0;
  const span = Date.parse(entry.ended_at) - Date.parse(entry.started_at);
  return Number.isFinite(span) ? Math.max(0, Math.round(span / 60_000)) : 0;
}

/** Local day key an event belongs to (start date for all-day events). */
export function eventDay(event: CalendarEvent): string {
  return event.all_day
    ? (event.start_date ?? event.start_at?.slice(0, 10) ?? '')
    : (event.start_at?.slice(0, 10) ?? '');
}
