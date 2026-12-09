/** Money lives in INTEGER minor units everywhere outside this module. */

/** CZK 1234.56 → 123456. Round to avoid binary float drift (1.005 * 100). */
export function majorToMinor(major: number): number {
  return Math.round(major * 100);
}

/** 123456 → 1234.56. */
export function minorToMajor(minor: number): number {
  return minor / 100;
}

export function formatMoney(
  minor: number | null | undefined,
  currency = 'CZK',
  options: { signDisplay?: 'auto' | 'always' | 'never' } = {},
): string {
  if (minor === null || minor === undefined || !Number.isFinite(minor)) return '—';
  return new Intl.NumberFormat(undefined, {
    style: 'currency',
    currency,
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
    signDisplay: options.signDisplay ?? 'auto',
  }).format(minorToMajor(minor));
}

/** A month input for <input type="month"> and GET /money/overview?month=. */
export function monthKey(date = new Date()): string {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, '0');
  return `${year}-${month}`;
}

export function shiftMonth(month: string, delta: number): string {
  const [year, part] = month.split('-');
  const parsed = Number(year) * 12 + Number(part) - 1 + delta;
  const shifted = new Date(Math.floor(parsed / 12), ((parsed % 12) + 12) % 12, 1);
  return monthKey(shifted);
}

/** Inclusive YYYY-MM-DD bounds, used by the transaction filter. */
export function monthRange(month: string): { from: string; to: string } {
  const [year, part] = month.split('-').map(Number);
  const last = new Date(year, part, 0).getDate();
  return { from: `${month}-01`, to: `${month}-${String(last).padStart(2, '0')}` };
}

export function monthLabel(month: string): string {
  const [year, part] = month.split('-').map(Number);
  if (!year || !part) return month;
  return new Intl.DateTimeFormat(undefined, { month: 'long', year: 'numeric' }).format(
    new Date(year, part - 1, 1),
  );
}

/** Defensive readers for read-model rows whose exact keys depend on the backend. */
export function spendName(row: {
  name?: string | null;
  category_name?: string | null;
  category?: string | null;
  category_id?: number | null;
}): string {
  return row.name ?? row.category_name ?? row.category ?? (row.category_id ? `Kategorie ${row.category_id}` : 'Ostatní · Other');
}

export function spendMinor(row: {
  amount_minor?: number;
  spent_minor?: number;
  expense_minor?: number;
  actual_minor?: number;
}): number {
  return row.spent_minor ?? row.actual_minor ?? row.expense_minor ?? row.amount_minor ?? 0;
}

export function budgetMinor(row: {
  amount_minor?: number;
  budget_minor?: number;
}): number {
  return row.budget_minor ?? row.amount_minor ?? 0;
}
