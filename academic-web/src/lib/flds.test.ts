import { describe, expect, it } from 'vitest';
import {
  FIELD_SEPARATOR,
  cardBack,
  cardFront,
  cardPreview,
  splitFields,
  stripHtml,
  tagsOf,
} from './flds';

describe('flds', () => {
  it('splits raw Anki fields on the unit separator', () => {
    expect(splitFields(`front${FIELD_SEPARATOR}back${FIELD_SEPARATOR}extra`)).toEqual([
      'front',
      'back',
      'extra',
    ]);
  });

  it('strips common HTML and decodes basic entities', () => {
    expect(stripHtml('<p>One &amp; two</p><br>three&nbsp;four')).toBe('One & two\n\nthree four');
    expect(stripHtml('<div>a</div><div>b</div>')).toBe('a\nb');
  });

  it('uses sfld only as a fallback for the card front', () => {
    expect(cardFront({ flds: `${FIELD_SEPARATOR}back`, sfld: 'Fallback' })).toBe('Fallback');
    expect(cardFront({ flds: `Front${FIELD_SEPARATOR}Back`, sfld: 'Fallback' })).toBe('Front');
    expect(cardBack({ flds: `Front${FIELD_SEPARATOR}Back${FIELD_SEPARATOR}Extra` })).toBe(
      'Back · Extra',
    );
  });

  it('truncates previews and normalizes whitespace', () => {
    expect(cardPreview({ flds: `one   two three${FIELD_SEPARATOR}`, sfld: '' }, 8)).toBe('one two…');
    expect(cardPreview({ flds: `short${FIELD_SEPARATOR}`, sfld: '' }, 20)).toBe('short');
  });

  it('normalizes a tag string into unique tokens', () => {
    expect(tagsOf({ tags: '  algebra   exam\nlinear  ' })).toEqual([
      'algebra',
      'exam',
      'linear',
    ]);
    expect(tagsOf({ tags: '' })).toEqual([]);
  });
});
