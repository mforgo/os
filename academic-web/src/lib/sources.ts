/** Pure helpers for the System › Sources view (design/10 §10.13, §10.19). */

export type SourceTone = 'ok' | 'warn' | 'bad' | 'idle';

const OK_STATUSES = new Set([
  'ok',
  'success',
  'succeeded',
  'healthy',
  'connected',
  'synced',
  'active',
]);
const BAD_STATUSES = new Set([
  'error',
  'failed',
  'failure',
  'critical',
  'reauth_required',
  'unauthorized',
  'expired',
]);
const WARN_STATUSES = new Set([
  'warn',
  'warning',
  'degraded',
  'stale',
  'skipped',
  'partial',
  'syncing',
  'running',
  'pending',
]);
/** Maps any backend status string to a badge tone; unknown values stay neutral. */
export function sourceStatusTone(status: string | null | undefined): SourceTone {
  const value = (status ?? '').trim().toLowerCase();
  if (!value) return 'idle';
  if (OK_STATUSES.has(value)) return 'ok';
  if (BAD_STATUSES.has(value)) return 'bad';
  if (WARN_STATUSES.has(value)) return 'warn';
  return 'idle';
}

/** Global badge classes used by the light-theme panels in app.css. */
export function sourceStatusBadgeClass(status: string | null | undefined): string {
  switch (sourceStatusTone(status)) {
    case 'ok':
      return 'badge badge-sage';
    case 'warn':
      return 'badge badge-amber';
    case 'bad':
      return 'badge badge-rose';
    default:
      return 'badge';
  }
}

const COUNTER_LABELS: Record<string, string> = {
  added: 'added',
  created: 'created',
  inserted: 'inserted',
  updated: 'updated',
  changed: 'changed',
  removed: 'removed',
  deleted: 'deleted',
  skipped: 'skipped',
  failed: 'failed',
  errors: 'errors',
  seen: 'seen',
  total: 'total',
};

const ADDED_KEYS = new Set(['added', 'created', 'inserted']);

/** Renders sync counters as "added:2, updated:1" -> "+2 added · 1 updated". */
export function counterSummary(counters: Record<string, unknown> | null | undefined): string {
  if (!counters) return '';
  const parts: string[] = [];
  for (const [key, value] of Object.entries(counters)) {
    if (typeof value !== 'number' || !Number.isFinite(value) || value === 0) continue;
    const label = COUNTER_LABELS[key] ?? key.replace(/_/g, ' ');
    parts.push(ADDED_KEYS.has(key) ? `+${value} ${label}` : `${value} ${label}`);
  }
  return parts.join(' · ');
}

/** Short mixed Czech/English "last sync" label, e.g. "2 h ago · před 2 h". */
export function relativeSyncLabel(value: string | null | undefined, now: Date = new Date()): string {
  if (!value) return 'Never · Nikdy';
  const timestamp = Date.parse(value);
  if (!Number.isFinite(timestamp)) return 'Unknown · Neznámé';
  const minutes = Math.max(0, Math.round((now.getTime() - timestamp) / 60_000));
  if (minutes < 1) return 'just now · právě teď';
  if (minutes < 60) return `${minutes} min ago · před ${minutes} min`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago · před ${hours} h`;
  const days = Math.round(hours / 24);
  return `${days} d ago · před ${days} dny`;
}
