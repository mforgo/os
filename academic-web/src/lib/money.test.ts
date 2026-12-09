import { describe, expect, it } from 'vitest';
import {
  budgetMinor,
  formatMoney,
  majorToMinor,
  minorToMajor,
  monthKey,
  monthRange,
  shiftMonth,
  spendMinor,
} from './money';

describe('integer minor units', () => {
  it('converts major amounts to minor units without float drift', () => {
    expect(majorToMinor(1234.56)).toBe(123456);
    expect(majorToMinor(-0.1)).toBe(-10);
    expect(minorToMajor(123456)).toBe(1234.56);
  });

  it('formats a CZK amount by dividing stored minor units by 100', () => {
    const rendered = formatMoney(123456, 'CZK');
    expect(rendered).toContain('1');
    expect(rendered).toMatch(/56/);
    expect(formatMoney(null)).toBe('—');
  });

  it('reads flexible overview rows', () => {
    expect(spendMinor({ spent_minor: -1200 })).toBe(-1200);
    expect(spendMinor({ amount_minor: -900 })).toBe(-900);
    expect(budgetMinor({ budget_minor: 500000 })).toBe(500000);
  });

  it('builds month keys and inclusive date bounds', () => {
    expect(monthKey(new Date(2026, 10, 17))).toBe('2026-11');
    expect(monthRange('2026-02')).toEqual({ from: '2026-02-01', to: '2026-02-28' });
    expect(shiftMonth('2026-01', -1)).toBe('2025-12');
  });
});
