import { describe, expect, it } from 'vitest';
import {
  analyzeReviews,
  computeLongestStreak,
  computeStreak,
  createDailySeries,
  dueByDeck,
  lifecycleDistribution,
  ratingLabel,
  retentionOf,
  reviewCountByCard,
} from './analytics';
import type { Card, QueueCard, Review } from './types';

const NOW = new Date('2026-10-25T12:00:00Z');
const DAY = 86_400_000;

function review(
  id: number,
  cardId: number,
  daysAgo: number,
  rating: number,
  durationMs = 4_000,
): Review {
  return {
    id,
    card_id: cardId,
    review_time: NOW.getTime() - daysAgo * DAY,
    delta_t: 0,
    rating,
    review_state: 0,
    duration_ms: durationMs,
    sibling_key: null,
  };
}

function card(id: number, deckName: string | null): Card {
  return {
    id,
    note_id: id,
    deck_id: deckName ? 1 : null,
    ord: 0,
    due: null,
    source: 'test',
    model_id: 1,
    flds: `front${id}\x1fback${id}`,
    sfld: `front${id}`,
    tags: '',
    deck_name: deckName,
  };
}

function queueCard(id: number, state: QueueCard['state'], stability = 0): QueueCard {
  return {
    id,
    note_id: id,
    deck_id: 1,
    ord: 0,
    due: null,
    stability,
    difficulty: 5,
    last_review: null,
    lapses: 0,
    reps: 1,
    state,
  };
}

describe('retention and ratings', () => {
  it('defines retention as ratings of Good or Easy', () => {
    expect(retentionOf([])).toBeNull();
    expect(retentionOf([review(1, 1, 0, 1), review(2, 1, 0, 3)])).toBe(0.5);
    expect(retentionOf([review(1, 1, 0, 4)])).toBe(1);
    expect(ratingLabel(1)).toBe('Again');
    expect(ratingLabel(4)).toBe('Easy');
    expect(ratingLabel(9)).toBe('Rating 9');
  });
});

describe('daily activity and streaks', () => {
  it('aggregates reviews into a fixed-length daily series', () => {
    const daily = createDailySeries(
      [review(1, 1, 0, 4), review(2, 2, 0, 2), review(3, 1, 1, 3)],
      3,
      NOW,
    );

    expect(daily).toHaveLength(3);
    expect(daily.reduce((sum, day) => sum + day.reviews, 0)).toBe(3);
    expect(daily.at(-1)?.reviews).toBe(2);
    expect(daily.at(-1)?.retention).toBe(0.5);
    expect(daily.at(-1)?.durationMs).toBe(8_000);
    expect(daily.at(-2)?.reviews).toBe(1);
  });

  it('counts current and longest consecutive streaks', () => {
    const daily = createDailySeries(
      [
        review(1, 1, 0, 3),
        review(2, 1, 1, 3),
        review(3, 1, 2, 3),
        review(4, 1, 5, 3),
        review(5, 1, 6, 3),
      ],
      7,
      NOW,
    );

    expect(computeStreak(daily, NOW)).toBe(3);
    expect(computeLongestStreak(daily)).toBe(3);
    expect(computeLongestStreak([])).toBe(0);
  });

  it('keeps a streak alive when the latest review was yesterday', () => {
    const daily = createDailySeries([review(1, 1, 1, 3), review(2, 1, 2, 3)], 7, NOW);
    expect(computeStreak(daily, NOW)).toBe(2);
  });
});

describe('analyzeReviews', () => {
  it('summarizes the selected period and attributes decks', () => {
    const reviews = [
      review(1, 1, 0, 4, 1_000),
      review(2, 2, 0, 2, 3_000),
      review(3, 1, 1, 3, 5_000),
      review(4, 3, 40, 1, 9_000),
    ];
    const summary = analyzeReviews(
      reviews,
      [card(1, 'Algebra'), card(2, 'Algebra'), card(3, null)],
      30,
      NOW,
    );

    expect(summary.reviews).toBe(3);
    expect(summary.cardsReviewed).toBe(2);
    expect(summary.retention).toBeCloseTo(2 / 3);
    expect(summary.averageRating).toBe(3);
    expect(summary.averageDurationMs).toBe(3_000);
    expect(summary.activeDays).toBe(2);
    expect(summary.streak).toBe(2);
    expect(summary.ratings).toEqual({ 1: 0, 2: 1, 3: 1, 4: 1 });
    expect(summary.decks).toEqual([
      { deck: 'Algebra', reviews: 3, retention: 2 / 3, averageRating: 3 },
    ]);
  });

  it('labels cards without a deck as unfiled', () => {
    const summary = analyzeReviews([review(1, 99, 0, 3)], [], 30, NOW);
    expect(summary.decks[0]?.deck).toBe('Unfiled');
  });
});

describe('queue and card helpers', () => {
  it('maps numeric and named scheduler states into lifecycle buckets', () => {
    const buckets = lifecycleDistribution([
      queueCard(1, 0),
      queueCard(2, 'review'),
      queueCard(3, null, 2),
      queueCard(4, 2),
      queueCard(5, 3),
      queueCard(6, null, 0),
    ]);

    expect(Object.fromEntries(buckets.map((bucket) => [bucket.label, bucket.value]))).toEqual({
      New: 2,
      Review: 2,
      Relearning: 1,
      Learning: 1,
    });
  });

  it('counts cards per deck and reviews per card', () => {
    const cards = [card(1, 'Algebra'), card(2, 'Algebra'), card(3, null)];
    expect(Object.fromEntries(dueByDeck(cards))).toEqual({ Algebra: 2, Unfiled: 1 });

    const reviews = [review(1, 1, 0, 3), review(2, 1, 1, 3), review(3, 2, 0, 2)];
    expect(Object.fromEntries(reviewCountByCard(reviews))).toEqual({ 1: 2, 2: 1 });
  });
});
