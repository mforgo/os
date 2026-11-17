/** Pure Life-domain helpers: date distances, badges, labels and cadence. */

import { startOfDay, toDayKey } from './format';
import type { BirthdayAlert, Contact, DocumentKind, InteractionKind } from './types';

/** Seeded vocabularies from design/10 §10.12. Unknown server values pass through. */
export const CONTACT_RELATIONS: string[] = ['family', 'friend', 'colleague'];
export const DOCUMENT_KINDS: string[] = ['id', 'passport', 'insurance', 'contract', 'warranty', 'other'];
export const INTERACTION_KINDS: string[] = ['call', 'meet', 'message', 'other'];
export const MAINTENANCE_TARGET_TYPES: string[] = ['inventory', 'vehicle', 'home', 'account', 'other'];
export const MAINTENANCE_STATUSES: string[] = ['active', 'disabled', 'due'];

const CONTACT_RELATION_LABELS: Record<string, string> = {
  family: 'Rodina · Family',
  friend: 'Přítel · Friend',
  colleague: 'Kolega · Colleague',
};

const DOCUMENT_KIND_LABELS: Record<string, string> = {
  id: 'Průkaz · ID',
  passport: 'Pas · Passport',
  insurance: 'Pojištění · Insurance',
  contract: 'Smlouva · Contract',
  warranty: 'Záruka · Warranty',
  other: 'Jiné · Other',
};

const INTERACTION_KIND_LABELS: Record<string, string> = {
  call: 'Hovor · Call',
  meet: 'Setkání · Meet',
  message: 'Zpráva · Message',
  other: 'Jiné · Other',
};

const MAINTENANCE_TARGET_LABELS: Record<string, string> = {
  inventory: 'Majetek · Inventory',
  vehicle: 'Vozidlo · Vehicle',
  home: 'Domov · Home',
  account: 'Účet · Account',
  other: 'Jiné · Other',
};

const MAINTENANCE_STATUS_LABELS: Record<string, string> = {
  active: 'Aktivní · Active',
  disabled: 'Vypnuté · Disabled',
  due: 'Splatné · Due',
};

export function contactRelationLabel(relation: string | null | undefined): string {
  if (!relation) return '—';
  return CONTACT_RELATION_LABELS[relation] ?? relation;
}

export function documentKindLabel(kind: string | null | undefined): string {
  if (!kind) return '—';
  return DOCUMENT_KIND_LABELS[kind] ?? kind;
}

export function interactionKindLabel(kind: string | null | undefined): string {
  if (!kind) return '—';
  return INTERACTION_KIND_LABELS[kind] ?? kind;
}

export function maintenanceTargetLabel(target: string | null | undefined): string {
  if (!target) return '—';
  return MAINTENANCE_TARGET_LABELS[target] ?? target;
}

export function maintenanceStatusLabel(status: string | null | undefined): string {
  if (!status) return '—';
  return MAINTENANCE_STATUS_LABELS[status] ?? status;
}

const DAY_MS = 86_400_000;

/**
 * Calendar-day distance from `today` to a YYYY-MM-DD date (an ISO timestamp is
 * accepted too). Rounding keeps it correct across DST shifts. Invalid or
 * missing dates return null so callers can render a neutral badge.
 */
export function daysUntil(date: string | null | undefined, today: Date = new Date()): number | null {
  if (!date) return null;
  const datePart = date.slice(0, 10);
  let target: Date;
  if (/^\d{4}-\d{2}-\d{2}$/.test(datePart)) {
    const [year, month, day] = datePart.split('-').map(Number);
    target = new Date(year, month - 1, day);
  } else {
    target = new Date(date);
  }
  if (Number.isNaN(target.getTime())) return null;
  return Math.round((startOfDay(target).getTime() - startOfDay(today).getTime()) / DAY_MS);
}

/** Local YYYY-MM-DD, used for "mark done" and default interaction dates. */
export function lifeToday(today: Date = new Date()): string {
  return toDayKey(today);
}

export function daysAwayLabel(days: number): string {
  if (days === 0) return 'today · dnes';
  if (days === 1) return 'tomorrow · zítra';
  if (days > 1) return `in ${days} days · za ${days} dní`;
  const past = Math.abs(days);
  return `${past} days ago · před ${past} dny`;
}

/** `Marta · 20. 11. · in 3 days · 42y` — used in birthday alert panels. */
export function birthdayLabel(
  entry: Pick<BirthdayAlert, 'name' | 'date' | 'days_away' | 'age'>,
): string {
  const parts = entry.date.split('-');
  const date = parts.length === 3 ? `${parts[2]}. ${parts[1]}.` : entry.date;
  const age = typeof entry.age === 'number' && entry.age >= 0 ? ` · ${entry.age}y` : '';
  return `${entry.name} · ${date} · ${daysAwayLabel(entry.days_away)}${age}`;
}

export type BadgeTone = 'accent' | 'sage' | 'amber' | 'rose' | '';
export type LifeBadgeLevel = 'expired' | 'overdue' | 'soon' | 'ok' | 'none';

export interface LifeBadge {
  level: LifeBadgeLevel;
  label: string;
  tone: BadgeTone;
  className: string;
  days: number | null;
}

function badge(
  level: LifeBadgeLevel,
  label: string,
  tone: BadgeTone,
  days: number | null,
): LifeBadge {
  return { level, label, tone, className: tone ? `badge badge-${tone}` : 'badge', days };
}

/** Expiry badge: expired / <= 14 days / ok (warn threshold is 14 days per §10.12). */
export function expiryBadge(
  expiresOn: string | null | undefined,
  today: Date = new Date(),
  warnDays = 14,
): LifeBadge {
  const days = daysUntil(expiresOn, today);
  if (days === null) return badge('none', '—', '', null);
  if (days < 0) return badge('expired', 'Po splatnosti · Expired', 'rose', days);
  if (days === 0) return badge('soon', 'Dnes · Today', 'amber', days);
  if (days <= warnDays) return badge('soon', `Za ${days} dní · ${days}d`, 'amber', days);
  return badge('ok', 'V pořádku · OK', 'sage', days);
}

/** Due badge for maintenance rules: overdue / due soon / ok. */
export function dueBadge(
  nextDueOn: string | null | undefined,
  today: Date = new Date(),
  warnDays = 14,
): LifeBadge {
  const days = daysUntil(nextDueOn, today);
  if (days === null) return badge('none', '—', '', null);
  if (days < 0) return badge('overdue', 'Po termínu · Overdue', 'rose', days);
  if (days === 0) return badge('soon', 'Dnes · Today', 'amber', days);
  if (days <= warnDays) return badge('soon', `Za ${days} dní · ${days}d`, 'amber', days);
  return badge('ok', 'V termínu · OK', 'sage', days);
}

/** Same 14-day window as expiryBadge, worded for inventory warranties. */
export function warrantyBadge(
  warrantyUntil: string | null | undefined,
  today: Date = new Date(),
  warnDays = 14,
): LifeBadge {
  const days = daysUntil(warrantyUntil, today);
  if (days === null) return badge('none', '—', '', null);
  if (days < 0) return badge('expired', 'Po záruce · Expired', 'rose', days);
  if (days === 0) return badge('soon', 'Končí dnes · Today', 'amber', days);
  if (days <= warnDays) return badge('soon', `Záruka ${days}d · Soon`, 'amber', days);
  return badge('ok', 'V záruce · OK', 'sage', days);
}

export interface ContactCadence {
  overdue: boolean;
  label: string;
  tone: BadgeTone;
  className: string;
  daysSince: number | null;
}

/**
 * Cadence badge for a contact. The server's `overdue_contact` flag is
 * authoritative; when absent we fall back to last_contact_on + cadence days.
 */
export function contactCadence(
  contact: Pick<Contact, 'last_contact_on' | 'contact_cadence_days' | 'overdue_contact'>,
  today: Date = new Date(),
): ContactCadence {
  const cadence = contact.contact_cadence_days ?? 0;
  const elapsed = daysUntil(contact.last_contact_on, today);
  const daysSince = elapsed === null ? null : -elapsed;
  const byDate = daysSince !== null && cadence > 0 && daysSince > cadence;
  const overdue = contact.overdue_contact === true || byDate;
  if (cadence <= 0 && !overdue) {
    return { overdue: false, label: 'Bez kadence · No cadence', tone: '', className: 'badge', daysSince };
  }
  if (overdue) {
    const late = daysSince !== null && cadence > 0 ? daysSince - cadence : null;
    const suffix = late !== null && late > 0 ? ` +${late}d` : '';
    return {
      overdue: true,
      label: `Po termínu · Overdue${suffix}`,
      tone: 'rose',
      className: 'badge badge-rose',
      daysSince,
    };
  }
  return {
    overdue: false,
    label: `Kontakt OK · ${daysSince ?? 0}/${cadence}d`,
    tone: 'sage',
    className: 'badge badge-sage',
    daysSince,
  };
}

/** Convenience for quick-add selects whose values are plain strings. */
export function asDocumentKind(value: string): DocumentKind {
  return value as DocumentKind;
}

export function asInteractionKind(value: string): InteractionKind {
  return value as InteractionKind;
}
