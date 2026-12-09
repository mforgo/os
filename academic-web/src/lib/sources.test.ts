import { describe, expect, it } from 'vitest';
import {
  counterSummary,
  relativeSyncLabel,
  sourceStatusBadgeClass,
  sourceStatusTone,
} from './sources';

describe('source status tones', () => {
  it('maps ok, error, warning and unknown statuses to badge tones', () => {
    expect(sourceStatusTone('ok')).toBe('ok');
    expect(sourceStatusTone(' HEALTHY ')).toBe('ok');
    expect(sourceStatusTone('error')).toBe('bad');
    expect(sourceStatusTone('reauth_required')).toBe('bad');
    expect(sourceStatusTone('degraded')).toBe('warn');
    expect(sourceStatusTone('skipped')).toBe('warn');
    expect(sourceStatusTone('never')).toBe('idle');
    expect(sourceStatusTone('something_new')).toBe('idle');
    expect(sourceStatusTone(null)).toBe('idle');
  });

  it('maps tones to the shared light-theme badge classes', () => {
    expect(sourceStatusBadgeClass('ok')).toBe('badge badge-sage');
    expect(sourceStatusBadgeClass('error')).toBe('badge badge-rose');
    expect(sourceStatusBadgeClass('degraded')).toBe('badge badge-amber');
    expect(sourceStatusBadgeClass('never')).toBe('badge');
  });
});

describe('counterSummary', () => {
  it('renders numeric counters in backend order and skips zeros', () => {
    expect(counterSummary({ added: 2, updated: 1, skipped: 0 })).toBe('+2 added · 1 updated');
    expect(counterSummary({ created: 3, failed: 1 })).toBe('+3 created · 1 failed');
    expect(counterSummary({ records_seen: 4 })).toBe('4 records seen');
  });

  it('stays empty for missing or non-numeric counters', () => {
    expect(counterSummary(null)).toBe('');
    expect(counterSummary(undefined)).toBe('');
    expect(counterSummary({})).toBe('');
    expect(counterSummary({ added: 'many', updated: null })).toBe('');
  });
});

describe('relativeSyncLabel', () => {
  const now = new Date('2026-11-17T12:00:00Z');

  it('describes recent and older syncs with mixed Czech/English labels', () => {
    expect(relativeSyncLabel(null, now)).toBe('Never · Nikdy');
    expect(relativeSyncLabel('', now)).toBe('Never · Nikdy');
    expect(relativeSyncLabel('not-a-date', now)).toBe('Unknown · Neznámé');
    expect(relativeSyncLabel('2026-11-17T11:59:40Z', now)).toBe('just now · právě teď');
    expect(relativeSyncLabel('2026-11-17T11:30:00Z', now)).toBe('30 min ago · před 30 min');
    expect(relativeSyncLabel('2026-11-17T09:00:00Z', now)).toBe('3 h ago · před 3 h');
    expect(relativeSyncLabel('2026-11-14T12:00:00Z', now)).toBe('3 d ago · před 3 dny');
  });

  it('does not render a future timestamp as a negative age', () => {
    expect(relativeSyncLabel('2026-11-17T12:10:00Z', now)).toBe('just now · právě teď');
  });
});
