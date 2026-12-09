/** Hash route for a search result, or null when the entity has no known view. */
export function entityRoute(entityType: string): string | null {
  if (typeof entityType !== 'string') return null;
  if (entityType.trim().toLowerCase() === 'commitment') return '#/plan';
  return null;
}
