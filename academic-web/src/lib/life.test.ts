import { describe, expect, it } from 'vitest';
import {
  asDocumentKind,
  asInteractionKind,
  birthdayLabel,
  contactCadence,
  contactRelationLabel,
  daysAwayLabel,
  daysUntil,
  documentKindLabel,
  dueBadge,
  expiryBadge,
  interactionKindLabel,
  lifeToday,
  maintenanceStatusLabel,
  maintenanceTargetLabel,
  warrantyBadge,
} from './life';

const TODAY = new Date(2026, 10, 17);

describe('Life vocabulary helpers', () => {
  it('labels seeded values in mixed Czech/English and passes unknown values through', () => {
    expect(contactRelationLabel('family')).toBe('Rodina · Family');
    expect(contactRelationLabel('friend')).toBe('Přítel · Friend');
    expect(contactRelationLabel('colleague')).toBe('Kolega · Colleague');
    expect(contactRelationLabel('neighbour')).toBe('neighbour');
    expect(documentKindLabel('id')).toBe('Průkaz · ID');
    expect(documentKindLabel('insurance')).toBe('Pojištění · Insurance');
    expect(documentKindLabel('custom')).toBe('custom');
    expect(interactionKindLabel('call')).toBe('Hovor · Call');
    expect(interactionKindLabel('meet')).toBe('Setkání · Meet');
    expect(maintenanceTargetLabel('vehicle')).toBe('Vozidlo · Vehicle');
    expect(maintenanceStatusLabel('active')).toBe('Aktivní · Active');
    expect(documentKindLabel(null)).toBe('—');
  });

  it('passes string select values through as vocabulary types', () => {
    expect(asDocumentKind('passport')).toBe('passport');
    expect(asInteractionKind('message')).toBe('message');
  });
});

describe('Life date helpers', () => {
  it('computes inclusive-free calendar day distances', () => {
    expect(daysUntil('2026-11-17', TODAY)).toBe(0);
    expect(daysUntil('2026-11-20', TODAY)).toBe(3);
    expect(daysUntil('2026-11-16', TODAY)).toBe(-1);
    expect(daysUntil('2026-11-20T09:00:00', TODAY)).toBe(3);
    expect(daysUntil('', TODAY)).toBeNull();
    expect(daysUntil('not-a-date', TODAY)).toBeNull();
  });

  it('formats local day keys and relative day labels', () => {
    expect(lifeToday(TODAY)).toBe('2026-11-17');
    expect(daysAwayLabel(0)).toBe('today · dnes');
    expect(daysAwayLabel(1)).toBe('tomorrow · zítra');
    expect(daysAwayLabel(3)).toBe('in 3 days · za 3 dní');
    expect(daysAwayLabel(-2)).toBe('2 days ago · před 2 dny');
  });

  it('labels upcoming birthdays with date, distance and optional age', () => {
    expect(
      birthdayLabel({ name: 'Marta', date: '2026-11-20', days_away: 3, age: 42 }),
    ).toBe('Marta · 20. 11. · in 3 days · za 3 dní · 42y');
    expect(birthdayLabel({ name: 'Honza', date: '2026-11-17', days_away: 0, age: null })).toBe(
      'Honza · 17. 11. · today · dnes',
    );
  });
});

describe('Life badges', () => {
  it('splits expiry into expired / soon (14 days) / ok', () => {
    expect(expiryBadge('2026-11-16', TODAY)).toMatchObject({ level: 'expired', tone: 'rose', days: -1 });
    expect(expiryBadge('2026-12-01', TODAY)).toMatchObject({ level: 'soon', tone: 'amber', days: 14 });
    expect(expiryBadge('2026-11-30', TODAY)).toEqual({
      level: 'soon',
      label: 'Za 13 dní · 13d',
      tone: 'amber',
      className: 'badge badge-amber',
      days: 13,
    });
    expect(expiryBadge('2026-12-02', TODAY).level).toBe('ok');
    expect(expiryBadge(null, TODAY)).toMatchObject({ level: 'none', label: '—', tone: '' });
  });

  it('splits maintenance due dates into overdue / soon / ok', () => {
    expect(dueBadge('2026-11-16', TODAY)).toMatchObject({ level: 'overdue', tone: 'rose' });
    expect(dueBadge('2026-11-17', TODAY)).toMatchObject({ level: 'soon', label: 'Dnes · Today' });
    expect(dueBadge('2026-12-01', TODAY).level).toBe('soon');
    expect(dueBadge('2026-12-02', TODAY)).toMatchObject({ level: 'ok', label: 'V termínu · OK' });
    expect(dueBadge(null, TODAY).level).toBe('none');
  });

  it('words warranty badges for inventory items', () => {
    expect(warrantyBadge('2026-11-10', TODAY)).toMatchObject({
      level: 'expired',
      label: 'Po záruce · Expired',
    });
    expect(warrantyBadge('2026-11-25', TODAY).label).toBe('Záruka 8d · Soon');
    expect(warrantyBadge('2027-01-01', TODAY)).toMatchObject({ level: 'ok', label: 'V záruce · OK' });
    expect(warrantyBadge(null, TODAY).level).toBe('none');
  });
});

describe('contact cadence', () => {
  it('uses the server overdue flag when provided', () => {
    const result = contactCadence(
      { last_contact_on: '2026-11-16', contact_cadence_days: 30, overdue_contact: true },
      TODAY,
    );
    expect(result.overdue).toBe(true);
    expect(result.daysSince).toBe(1);
  });

  it('falls back to last_contact_on + cadence days', () => {
    const overdue = contactCadence(
      { last_contact_on: '2026-10-18', contact_cadence_days: 14, overdue_contact: false },
      TODAY,
    );
    expect(overdue.overdue).toBe(true);
    expect(overdue.label).toBe('Po termínu · Overdue +16d');
    expect(overdue.className).toBe('badge badge-rose');

    const healthy = contactCadence(
      { last_contact_on: '2026-11-10', contact_cadence_days: 30, overdue_contact: false },
      TODAY,
    );
    expect(healthy).toMatchObject({
      overdue: false,
      label: 'Kontakt OK · 7/30d',
      tone: 'sage',
    });
  });

  it('stays neutral without a cadence', () => {
    const result = contactCadence(
      { last_contact_on: null, contact_cadence_days: null, overdue_contact: false },
      TODAY,
    );
    expect(result).toMatchObject({
      overdue: false,
      label: 'Bez kadence · No cadence',
      tone: '',
      className: 'badge',
      daysSince: null,
    });
  });
});
