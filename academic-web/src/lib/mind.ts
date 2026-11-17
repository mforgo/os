/** Pure Mind-domain helpers: labels, tones, progress, journal trends and markdown. */

import { escapeHtml } from './content';
import { clamp, toDayKey } from './format';
import type {
  JournalEntry,
  LearningDomain,
  LearningStatus,
  ReadingKind,
  ReadingStatus,
} from './types';

/** Seeded vocabularies from design/10 §10.11. Unknown server values pass through. */
export const READING_KINDS: ReadingKind[] = ['book', 'paper', 'course', 'podcast', 'other'];
export const READING_STATUSES: ReadingStatus[] = ['planned', 'reading', 'finished', 'abandoned'];
export const LEARNING_DOMAINS: LearningDomain[] = ['language', 'cert', 'math', 'quantum', 'other'];
export const LEARNING_STATUSES: LearningStatus[] = ['active', 'paused', 'done'];

const READING_KIND_LABELS: Record<string, string> = {
  book: 'Kniha · Book',
  paper: 'Článek · Paper',
  course: 'Kurz · Course',
  podcast: 'Podcast',
  other: 'Jiné · Other',
};

const READING_STATUS_LABELS: Record<string, string> = {
  planned: 'Plánované · Planned',
  reading: 'Čtu · Reading',
  finished: 'Přečteno · Finished',
  abandoned: 'Vzdáno · Abandoned',
};

const LEARNING_DOMAIN_LABELS: Record<string, string> = {
  language: 'Jazyky · Language',
  cert: 'Certifikace · Cert',
  math: 'Matematika · Math',
  quantum: 'Kvantová · Quantum',
  other: 'Jiné · Other',
};

const LEARNING_STATUS_LABELS: Record<string, string> = {
  active: 'Aktivní · Active',
  paused: 'Pozastaveno · Paused',
  done: 'Hotovo · Done',
};

export function readingKindLabel(kind: string): string {
  return READING_KIND_LABELS[kind] ?? kind;
}

export function readingStatusLabel(status: string): string {
  return READING_STATUS_LABELS[status] ?? status;
}

export function learningDomainLabel(domain: string): string {
  return LEARNING_DOMAIN_LABELS[domain] ?? domain;
}

export function learningStatusLabel(status: string): string {
  return LEARNING_STATUS_LABELS[status] ?? status;
}

/** Badge colour for a reading or learning status (shared with app.css utilities). */
export function statusTone(status: string): 'accent' | 'sage' | 'amber' | 'rose' | '' {
  switch (status) {
    case 'reading':
    case 'active':
      return 'accent';
    case 'finished':
    case 'done':
      return 'sage';
    case 'planned':
    case 'paused':
      return 'amber';
    case 'abandoned':
      return 'rose';
    default:
      return '';
  }
}

export function statusBadgeClass(status: string): string {
  const tone = statusTone(status);
  return tone ? `badge badge-${tone}` : 'badge';
}

/** Clamp a stored percentage to the 0–100 range used by the progress bar. */
export function progressPercent(pct: number | null | undefined): number {
  if (pct == null || !Number.isFinite(pct)) return 0;
  return Math.round(clamp(pct, 0, 100));
}

export function progressLabel(pct: number | null | undefined): string {
  if (pct == null || !Number.isFinite(pct)) return '—';
  return `${progressPercent(pct)} %`;
}

export function ratingLabel(rating: number | null | undefined): string {
  if (rating == null || !Number.isFinite(rating)) return '—';
  return `${rating}/5`;
}

/** Journal frontmatter numbers arrive as numbers or as numeric strings. */
export function scoreValue(value: number | string | null | undefined): number | null {
  if (typeof value === 'number') return Number.isFinite(value) ? value : null;
  if (typeof value === 'string' && value.trim()) {
    const parsed = Number(value.trim());
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
}

export interface JournalTrend {
  daysWritten: number;
  moodAvg: number | null;
  energyAvg: number | null;
  moodDelta: number | null;
  energyDelta: number | null;
}

function mean(values: number[]): number | null {
  if (values.length === 0) return null;
  const sum = values.reduce((total, value) => total + value, 0);
  return Math.round((sum / values.length) * 10) / 10;
}

function delta(values: number[]): number | null {
  if (values.length < 2) return null;
  return Math.round((values[values.length - 1] - values[0]) * 10) / 10;
}

/** Week snapshot for the overview: days written, averages and first→last change. */
export function journalTrend(
  entries: Pick<JournalEntry, 'date' | 'mood' | 'energy'>[],
): JournalTrend {
  const sorted = [...entries].sort((a, b) => a.date.localeCompare(b.date));
  const mood = sorted.map((entry) => scoreValue(entry.mood)).filter((value): value is number => value !== null);
  const energy = sorted
    .map((entry) => scoreValue(entry.energy))
    .filter((value): value is number => value !== null);
  return {
    daysWritten: new Set(sorted.map((entry) => entry.date)).size,
    moodAvg: mean(mood),
    energyAvg: mean(energy),
    moodDelta: delta(mood),
    energyDelta: delta(energy),
  };
}

/** Inclusive Monday–Sunday day keys for the week containing `today`. */
export function weekBounds(today = new Date()): { from: string; to: string } {
  const date = new Date(today);
  date.setHours(0, 0, 0, 0);
  date.setDate(date.getDate() - ((date.getDay() + 6) % 7));
  const from = toDayKey(date);
  date.setDate(date.getDate() + 6);
  return { from, to: toDayKey(date) };
}

function inlineMarkdown(value: string): string {
  return escapeHtml(value)
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/`([^`]+)`/g, '<code>$1</code>');
}

/**
 * Minimal, safe markdown for an Obsidian daily note: headings, bullets (incl.
 * `- [ ]` tasks), quotes, rules and inline emphasis. Input is escaped first,
 * so the returned string can go straight into the RichText component.
 */
export function journalMarkdownToHtml(markdown: string): string {
  if (!markdown?.trim()) return '';
  const blocks: string[] = [];
  let paragraph: string[] = [];
  let listItems: string[] = [];

  const flushParagraph = () => {
    if (paragraph.length === 0) return;
    blocks.push(`<p>${inlineMarkdown(paragraph.join(' '))}</p>`);
    paragraph = [];
  };
  const flushList = () => {
    if (listItems.length === 0) return;
    blocks.push(`<ul>${listItems.join('')}</ul>`);
    listItems = [];
  };

  for (const rawLine of markdown.replace(/\r\n?/g, '\n').split('\n')) {
    const line = rawLine.trim();
    if (!line) {
      flushParagraph();
      flushList();
      continue;
    }
    const heading = /^(#{1,6})\s+(.*)$/.exec(line);
    if (heading) {
      flushParagraph();
      flushList();
      const level = Math.min(4, heading[1].length + 1);
      blocks.push(`<h${level}>${inlineMarkdown(heading[2])}</h${level}>`);
      continue;
    }
    const bullet = /^[-*]\s+(.*)$/.exec(line);
    if (bullet) {
      flushParagraph();
      const task = /^\[([ xX])\]\s+(.*)$/.exec(bullet[1]);
      const text = task
        ? `${task[1].toLowerCase() === 'x' ? '☑' : '☐'} ${task[2]}`
        : bullet[1];
      listItems.push(`<li>${inlineMarkdown(text)}</li>`);
      continue;
    }
    if (/^(---+|\*\*\*+)$/.test(line)) {
      flushParagraph();
      flushList();
      blocks.push('<hr>');
      continue;
    }
    if (line.startsWith('>')) {
      flushParagraph();
      flushList();
      blocks.push(`<blockquote>${inlineMarkdown(line.replace(/^>\s?/, ''))}</blockquote>`);
      continue;
    }
    flushList();
    paragraph.push(line);
  }
  flushParagraph();
  flushList();
  return blocks.join('\n');
}
