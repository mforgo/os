import { describe, expect, it } from 'vitest';
import {
  UNAVAILABLE,
  alertName,
  asArray,
  asNumber,
  asRecord,
  completedAtLabel,
  countOf,
  habitSummary,
  isErrorSection,
  kindLabel,
  lifeAlertCount,
  metricLabel,
  sectionData,
  sectionError,
  unavailableNote,
  weekLabel,
} from './weekly';

describe('weekly section guards', () => {
  it('detects only plain error objects', () => {
    expect(isErrorSection({ error: 'finance disabled' })).toBe(true);
    expect(isErrorSection({ error: '' })).toBe(true);
    expect(isErrorSection({ items: [] })).toBe(false);
    expect(isErrorSection([{ error: 'nested' }])).toBe(false);
    expect(isErrorSection(null)).toBe(false);
    expect(isErrorSection('error')).toBe(false);
    expect(isErrorSection({ error: 42 })).toBe(false);
  });

  it('returns section error text with a fallback for empty messages', () => {
    expect(sectionError({ error: 'life.db locked' })).toBe('life.db locked');
    expect(sectionError({ error: '  ' })).toBe(UNAVAILABLE);
    expect(sectionError({ days_written: 3 })).toBeNull();
    expect(sectionError(undefined)).toBeNull();
    expect(unavailableNote({ error: 'offline' })).toBe('offline');
    expect(unavailableNote(undefined)).toBe(UNAVAILABLE);
  });

  it('returns data only when a section is present and not an error', () => {
    expect(sectionData<string[]>({ error: 'x' })).toBeNull();
    expect(sectionData<string[]>(undefined)).toBeNull();
    expect(sectionData<string[]>(null)).toBeNull();
    expect(sectionData<string[]>(['a'])).toEqual(['a']);
  });

  it('reads untrusted values defensively', () => {
    expect(asArray([1, 2])).toEqual([1, 2]);
    expect(asArray({ length: 2 })).toEqual([]);
    expect(asRecord({ a: 1 })).toEqual({ a: 1 });
    expect(asRecord([])).toBeNull();
    expect(asNumber(7)).toBe(7);
    expect(asNumber(Number.NaN)).toBeNull();
    expect(asNumber('7')).toBeNull();
    expect(countOf(['a', 'b', 'c'])).toBe(3);
    expect(countOf({})).toBe(0);
  });
});

describe('weekly label formatters', () => {
  it('formats an inclusive week range without timezone drift', () => {
    expect(weekLabel('2026-11-16', '2026-11-22')).toBe('16. 11. – 22. 11. 2026');
    expect(weekLabel('2026-12-28', '2027-01-03')).toBe('28. 12. 2026 – 3. 1. 2027');
    expect(weekLabel('2026-11-16T00:00:00Z', '2026-11-22T23:59:59Z')).toBe(
      '16. 11. – 22. 11. 2026',
    );
    expect(weekLabel(null, '2026-11-22')).toBe('—');
  });

  it('labels completion kinds and timestamps', () => {
    expect(kindLabel('task')).toBe('Úkol · Task');
    expect(kindLabel('habit')).toBe('Návyk · Habit');
    expect(kindLabel('custom')).toBe('custom');
    expect(kindLabel(null)).toBe('—');
    expect(completedAtLabel('2026-11-17T12:30:45Z')).toBe('17. 11. 12:30');
    expect(completedAtLabel('2026-11-17')).toBe('17. 11. 2026');
    expect(completedAtLabel(undefined)).toBe('—');
  });
});

describe('weekly summaries', () => {
  it('summarizes habit adherence and ignores malformed rows', () => {
    expect(
      habitSummary({
        from: '2026-11-16',
        to: '2026-11-22',
        habits: [
          { done: 5, expected: 7, adherence: 0.71 },
          { done: 3, expected: 3, adherence: 1 },
          { done: 'n/a', expected: null, adherence: null },
        ],
      }),
    ).toEqual({ habits: 3, done: 8, expected: 10, adherence: 0.855 });
    expect(habitSummary({ error: 'plan unavailable' })).toEqual({
      habits: 0,
      done: 0,
      expected: 0,
      adherence: null,
    });
  });

  it('counts life alerts and formats metric buckets', () => {
    expect(
      lifeAlertCount({
        birthdays: [{ name: 'Marta' }],
        documents: [],
        maintenance: [{ title: 'Oil change' }, { title: 'Filters' }],
      }),
    ).toBe(3);
    expect(lifeAlertCount({ error: 'life.db locked' })).toBe(0);
    expect(metricLabel({ avg: 7.42, days: 5 })).toBe('7.4 · 5d');
    expect(metricLabel({ avg: null, days: 0 })).toBe('—');
    expect(alertName({ name: 'Marta' })).toBe('Marta');
    expect(alertName({ title: 'Passport' })).toBe('Passport');
    expect(alertName({ error: 'x' })).toBe('—');
  });
});
