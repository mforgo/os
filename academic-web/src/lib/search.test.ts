import { describe, expect, it } from 'vitest';
import { entityRoute } from './search';

describe('entityRoute', () => {
  it('maps commitments to the plan hash route', () => {
    expect(entityRoute('commitment')).toBe('#/plan');
  });

  it('ignores case and surrounding whitespace', () => {
    expect(entityRoute('Commitment')).toBe('#/plan');
    expect(entityRoute(' COMMITMENT ')).toBe('#/plan');
  });

  it('returns null for unknown or missing entity types', () => {
    expect(entityRoute('journal')).toBeNull();
    expect(entityRoute('commitments')).toBeNull();
    expect(entityRoute('')).toBeNull();
    expect(entityRoute(undefined as unknown as string)).toBeNull();
  });
});
