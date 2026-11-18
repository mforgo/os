import { describe, expect, it } from 'vitest';
import { addDays, addMonths, elapsedClock, entryMinutes, eventDay, eventTime, formatClock, formatMinutes, monthGrid, monthKey, weekStart } from './time';
import type { CalendarEvent, TimeEntry } from './types';

function event(overrides: Partial<CalendarEvent> = {}): CalendarEvent {
  return {
    id: 1,
    calendar_id: 1,
    uid: 'uid-1',
    title: 'Lecture',
    description: null,
    location: null,
    start_at: '2026-11-17T09:30:00',
    end_at: '2026-11-17T11:00:00',
    all_day: false,
    start_date: null,
    end_date: null,
    tz: 'Europe/Prague',
    status: 'confirmed',
    source: 'local',
    meta: {},
    created_at: '2026-11-17T08:00:00',
    updated_at: '2026-11-17T08:00:00',
    ...overrides,
  };
}

function entry(overrides: Partial<TimeEntry> = {}): TimeEntry {
  return {
    id: 1,
    commitment_id: null,
    project_id: null,
    title: 'Writing',
    started_at: '2026-11-17T09:00:00Z',
    ended_at: '2026-11-17T10:30:00Z',
    duration_min: null,
    note: null,
    source: 'manual',
    created_at: '2026-11-17T09:00:00Z',
    updated_at: '2026-11-17T10:30:00Z',
    ...overrides,
  };
}

describe('calendar day helpers', () => {
  it('moves across month and year boundaries with local day keys', () => {
    expect(addDays('2026-11-30', 1)).toBe('2026-12-01');
    expect(addDays('2026-12-31', 1)).toBe('2027-01-01');
    expect(addDays('2026-03-01', -1)).toBe('2026-02-28');
  });

  it('starts weeks on Monday, also for Sundays', () => {
    expect(weekStart('2026-11-17')).toBe('2026-11-16');
    expect(weekStart('2026-11-22')).toBe('2026-11-16');
    expect(weekStart('2026-11-23')).toBe('2026-11-23');
  });

  it('resolves the day key for all-day and timed events', () => {
    expect(eventDay(event())).toBe('2026-11-17');
    expect(eventDay(event({ all_day: true, start_date: '2026-11-20', start_at: null }))).toBe('2026-11-20');
  });

  it('builds a Monday-anchored 6×7 grid that covers the whole month', () => {
    const cells = monthGrid('2026-11-18');
    expect(cells).toHaveLength(42);
    expect(cells[0]?.day).toBe('2026-10-26'); // Monday before 1 Nov
    expect(cells[0]?.inMonth).toBe(false);
    expect(cells.at(-1)?.day).toBe('2026-12-06');
    expect(cells.filter((cell) => cell.inMonth)).toHaveLength(30); // November 2026
    expect(cells.find((cell) => cell.day === '2026-11-01')?.inMonth).toBe(true);
    expect(cells.find((cell) => cell.day === '2026-11-30')?.inMonth).toBe(true);
    expect(monthKey('2026-11-18')).toBe('2026-11');
  });

  it('covers February in a leap year and rejects malformed anchors', () => {
    const cells = monthGrid('2024-02-14');
    expect(cells.filter((cell) => cell.inMonth)).toHaveLength(29);
    expect(cells.find((cell) => cell.day === '2024-02-29')?.inMonth).toBe(true);
    expect(monthGrid('not-a-day')).toEqual([]);
  });

  it('shifts whole months, clamping the day to the target month', () => {
    expect(addMonths('2026-11-18', 1)).toBe('2026-12-18');
    expect(addMonths('2026-11-18', -1)).toBe('2026-10-18');
    expect(addMonths('2026-01-31', 1)).toBe('2026-02-28');
    expect(addMonths('2024-01-31', 1)).toBe('2024-02-29');
    expect(addMonths('2026-12-15', 2)).toBe('2027-02-15');
    expect(addMonths('bad', 1)).toBe('bad');
  });
});

describe('time display helpers', () => {
  it('formats compact minute totals and stopwatch elapsed time', () => {
    expect(formatMinutes(0)).toBe('0 min');
    expect(formatMinutes(45)).toBe('45 min');
    expect(formatMinutes(120)).toBe('2 h');
    expect(formatMinutes(135)).toBe('2 h 15 min');
    expect(formatMinutes(null)).toBe('—');
    expect(elapsedClock(0)).toBe('00:00:00');
    expect(elapsedClock(3_723_000)).toBe('01:02:03');
  });

  it('labels event times and uses a 24-hour clock', () => {
    expect(eventTime(event())).toBe('09:30–11:00');
    expect(eventTime(event({ all_day: true }))).toBe('Celý den · All day');
    expect(formatClock(null)).toBe('—');
  });

  it('uses stored durations and falls back to timestamps', () => {
    expect(entryMinutes(entry({ duration_min: 75 }))).toBe(75);
    expect(entryMinutes(entry())).toBe(90);
    expect(entryMinutes(entry({ ended_at: null }))).toBe(0);
  });
});
