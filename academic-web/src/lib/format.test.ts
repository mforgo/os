import { describe, expect, it } from 'vitest';
import {
  clamp,
  formatBytes,
  formatDate,
  formatDateTime,
  formatDuration,
  formatNumber,
  formatPercent,
  plural,
  titleCase,
  toDayKey,
  truncate,
} from './format';

describe('number and percentage formatting', () => {
  it('formats absent and finite values safely', () => {
    expect(formatPercent(null)).toBe('—');
    expect(formatPercent(Number.NaN)).toBe('—');
    expect(formatPercent(0.756, 1)).toBe('75.6%');
    expect(formatNumber(12.7)).toMatch(/^13$/);
  });

  it('formats byte and duration magnitudes', () => {
    expect(formatBytes(-1)).toBe('—');
    expect(formatBytes(512)).toBe('512 B');
    expect(formatBytes(1536)).toBe('1.5 KB');
    expect(formatBytes(15 * 1024 * 1024)).toBe('15 MB');
    expect(formatDuration(null)).toBe('—');
    expect(formatDuration(420)).toBe('420 ms');
    expect(formatDuration(4_200)).toBe('4.2s');
    expect(formatDuration(65_000)).toBe('1m 5s');
  });

  it('pluralizes counts', () => {
    expect(plural(1, 'card')).toBe('1 card');
    expect(plural(2, 'card')).toBe('2 cards');
    expect(plural(0, 'entry', 'entries')).toBe('0 entries');
  });
});

describe('date and text formatting', () => {
  it('returns an em dash for absent or invalid dates', () => {
    expect(formatDate(null)).toBe('—');
    expect(formatDateTime('not-a-date')).toBe('—');
    expect(formatDate('2026-10-25T12:00:00Z')).toContain('2026');
  });

  it('produces UTC day keys', () => {
    expect(toDayKey(new Date(2026, 9, 25, 23, 30))).toBe('2026-10-25');
    expect(toDayKey(new Date(2026, 0, 2, 12, 0))).toBe('2026-01-02');
  });

  it('normalizes labels and truncates long text', () => {
    expect(titleCase('review_state-name')).toBe('Review State Name');
    expect(truncate('abcdef', 4)).toBe('abc…');
    expect(truncate('abc', 4)).toBe('abc');
    expect(clamp(12, 0, 10)).toBe(10);
    expect(clamp(-2, 0, 10)).toBe(0);
  });
});
