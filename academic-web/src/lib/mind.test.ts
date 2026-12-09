import { describe, expect, it } from 'vitest';
import {
  journalMarkdownToHtml,
  journalTrend,
  learningDomainLabel,
  learningStatusLabel,
  progressLabel,
  progressPercent,
  ratingLabel,
  readingKindLabel,
  readingStatusLabel,
  scoreValue,
  statusBadgeClass,
  statusTone,
  weekBounds,
} from './mind';

describe('Mind vocabulary helpers', () => {
  it('labels reading and learning values in mixed Czech/English', () => {
    expect(readingKindLabel('book')).toBe('Kniha · Book');
    expect(readingStatusLabel('reading')).toBe('Čtu · Reading');
    expect(learningDomainLabel('quantum')).toBe('Kvantová · Quantum');
    expect(learningStatusLabel('done')).toBe('Hotovo · Done');
    expect(readingKindLabel('zine')).toBe('zine');
  });

  it('maps statuses to badge tones', () => {
    expect(statusTone('reading')).toBe('accent');
    expect(statusTone('active')).toBe('accent');
    expect(statusTone('finished')).toBe('sage');
    expect(statusTone('done')).toBe('sage');
    expect(statusTone('planned')).toBe('amber');
    expect(statusTone('paused')).toBe('amber');
    expect(statusTone('abandoned')).toBe('rose');
    expect(statusTone('unknown')).toBe('');
    expect(statusBadgeClass('finished')).toBe('badge badge-sage');
    expect(statusBadgeClass('unknown')).toBe('badge');
  });
});

describe('Mind display helpers', () => {
  it('clamps and labels progress and ratings', () => {
    expect(progressPercent(-12)).toBe(0);
    expect(progressPercent(140)).toBe(100);
    expect(progressPercent(42.6)).toBe(43);
    expect(progressPercent(undefined)).toBe(0);
    expect(progressLabel(null)).toBe('—');
    expect(progressLabel(65)).toBe('65 %');
    expect(ratingLabel(null)).toBe('—');
    expect(ratingLabel(4)).toBe('4/5');
  });

  it('coerces frontmatter score values', () => {
    expect(scoreValue(4)).toBe(4);
    expect(scoreValue('5')).toBe(5);
    expect(scoreValue(' 3 ')).toBe(3);
    expect(scoreValue('high')).toBeNull();
    expect(scoreValue(null)).toBeNull();
  });

  it('summarises journal mood/energy trends over a week', () => {
    const trend = journalTrend([
      { date: '2026-11-17', mood: 3, energy: '2' },
      { date: '2026-11-16', mood: 5, energy: 4 },
      { date: '2026-11-17', mood: null, energy: null },
    ]);
    expect(trend.daysWritten).toBe(2);
    expect(trend.moodAvg).toBe(4);
    expect(trend.energyAvg).toBe(3);
    expect(trend.moodDelta).toBe(-2);
    expect(trend.energyDelta).toBe(-2);
    expect(journalTrend([])).toEqual({
      daysWritten: 0,
      moodAvg: null,
      energyAvg: null,
      moodDelta: null,
      energyDelta: null,
    });
  });

  it('uses Monday-to-Sunday week bounds', () => {
    expect(weekBounds(new Date(2026, 10, 17))).toEqual({
      from: '2026-11-16',
      to: '2026-11-22',
    });
    expect(weekBounds(new Date(2026, 10, 16))).toEqual({
      from: '2026-11-16',
      to: '2026-11-22',
    });
  });
});

describe('journalMarkdownToHtml', () => {
  it('renders headings, tasks, quotes and inline emphasis', () => {
    const html = journalMarkdownToHtml(
      '# Den\r\n\r\n**Win:** shipped _Phase E_.\r\n- [x] Reindex\r\n- [ ] Read\r\n> Quote',
    );
    expect(html).toContain('<h2>Den</h2>');
    expect(html).toContain('<strong>Win:</strong>');
    expect(html).toContain('<li>☑ Reindex</li>');
    expect(html).toContain('<li>☐ Read</li>');
    expect(html).toContain('<blockquote>Quote</blockquote>');
  });

  it('escapes raw HTML before emitting markup', () => {
    const html = journalMarkdownToHtml('<script>alert("x")</script> `code`');
    expect(html).not.toContain('<script>');
    expect(html).toContain('&lt;script&gt;');
    expect(html).toContain('<code>code</code>');
    expect(journalMarkdownToHtml('')).toBe('');
  });
});
