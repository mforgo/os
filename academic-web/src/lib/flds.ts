/**
 * Anki note fields are stored as one `\x1f`-separated string.
 * `sfld` is the sort field, not necessarily an additional field.
 */
export const FIELD_SEPARATOR = '\x1f';

export function splitFields(flds: string): string[] {
  return flds.split(FIELD_SEPARATOR);
}

export function stripHtml(input: string): string {
  return input
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<\/(?:p|div|li|tr|h[1-6])>/gi, '\n')
    .replace(/<[^>]*>/g, '')
    .replace(/&nbsp;/gi, ' ')
    .replace(/&amp;/gi, '&')
    .replace(/&lt;/gi, '<')
    .replace(/&gt;/gi, '>')
    .replace(/&quot;/gi, '"')
    .replace(/&#39;/gi, "'")
    .replace(/[ \t]+\n/g, '\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

export function cardFront(card: { flds: string; sfld: string }): string {
  const fields = splitFields(card.flds);
  return stripHtml(fields[0] || card.sfld || '(empty card)');
}

export function cardBack(card: { flds: string }): string {
  const fields = splitFields(card.flds);
  return stripHtml(fields.slice(1).join(' · '));
}

export function cardPreview(card: { flds: string; sfld: string }, length = 100): string {
  const text = cardFront(card).replace(/\s+/g, ' ');
  return text.length > length ? `${text.slice(0, length - 1)}…` : text;
}

export function tagsOf(card: { tags: string }): string[] {
  return card.tags
    .split(/\s+/)
    .map((tag) => tag.trim())
    .filter(Boolean);
}
