import type { Card, QueueCard, Review } from './types';
import { toDayKey } from './format';

const DAY_MS = 86_400_000;

export interface DailyActivity {
  key: string;
  date: Date;
  reviews: number;
  passed: number;
  retention: number | null;
  averageRating: number | null;
  durationMs: number;
}

export interface DeckPerformance {
  deck: string;
  reviews: number;
  retention: number | null;
  averageRating: number | null;
}

export interface AnalyticsSummary {
  reviews: number;
  cardsReviewed: number;
  retention: number | null;
  averageRating: number | null;
  averageDurationMs: number | null;
  activeDays: number;
  streak: number;
  currentStreak: number;
  daily: DailyActivity[];
  decks: DeckPerformance[];
  ratings: Record<1 | 2 | 3 | 4, number>;
}

export interface LifecycleBucket {
  label: string;
  value: number;
  state: number;
  tone: 'new' | 'learning' | 'review' | 'relearning';
}

const RATING_LABELS = ['Again', 'Hard', 'Good', 'Easy'] as const;

export function ratingLabel(rating: number): string {
  return RATING_LABELS[rating - 1] ?? `Rating ${rating}`;
}

export function retentionOf(reviews: Review[]): number | null {
  if (reviews.length === 0) return null;
  return reviews.filter((review) => review.rating >= 3).length / reviews.length;
}

function average(values: number[]): number | null {
  if (values.length === 0) return null;
  return values.reduce((sum, value) => sum + value, 0) / values.length;
}

export function createDailySeries(
  reviews: Review[],
  days: number | null,
  now = new Date(),
): DailyActivity[] {
  const today = new Date(now);
  today.setHours(0, 0, 0, 0);
  const earliest = reviews.reduce(
    (min, review) => Math.min(min, review.review_time),
    today.getTime(),
  );
  const desiredStart = days === null ? earliest : today.getTime() - (days - 1) * DAY_MS;
  const start = new Date(Math.min(desiredStart, today.getTime()));
  start.setHours(0, 0, 0, 0);

  const buckets = new Map<string, Review[]>();
  for (const review of reviews) {
    const key = toDayKey(new Date(review.review_time));
    const bucket = buckets.get(key);
    if (bucket) bucket.push(review);
    else buckets.set(key, [review]);
  }

  const series: DailyActivity[] = [];
  const cursor = new Date(start);
  while (cursor.getTime() <= today.getTime()) {
    const key = toDayKey(cursor);
    const bucket = buckets.get(key) ?? [];
    series.push({
      key,
      date: new Date(cursor),
      reviews: bucket.length,
      passed: bucket.filter((review) => review.rating >= 3).length,
      retention: retentionOf(bucket),
      averageRating: average(bucket.map((review) => review.rating)),
      durationMs: bucket.reduce((sum, review) => sum + review.duration_ms, 0),
    });
    cursor.setDate(cursor.getDate() + 1);
  }
  return series;
}

export function computeStreak(days: DailyActivity[], now = new Date()): number {
  const active = new Set(days.filter((day) => day.reviews > 0).map((day) => day.key));
  const cursor = new Date(now);
  cursor.setHours(0, 0, 0, 0);

  if (!active.has(toDayKey(cursor))) {
    cursor.setDate(cursor.getDate() - 1);
  }

  let streak = 0;
  while (active.has(toDayKey(cursor))) {
    streak += 1;
    cursor.setDate(cursor.getDate() - 1);
  }
  return streak;
}

export function computeLongestStreak(days: DailyActivity[]): number {
  let longest = 0;
  let current = 0;
  for (const day of days) {
    if (day.reviews > 0) {
      current += 1;
      longest = Math.max(longest, current);
    } else {
      current = 0;
    }
  }
  return longest;
}

export function analyzeReviews(
  reviews: Review[],
  cards: Card[],
  days: number | null,
  now = new Date(),
): AnalyticsSummary {
  const cutoff =
    days === null
      ? Number.NEGATIVE_INFINITY
      : now.getTime() - days * DAY_MS;
  const scoped = reviews.filter((review) => review.review_time >= cutoff);
  const daily = createDailySeries(scoped, days, now);
  const cardDecks = new Map(cards.map((card) => [card.id, card.deck_name ?? 'Unfiled']));
  const deckBuckets = new Map<string, Review[]>();

  for (const review of scoped) {
    const deck = cardDecks.get(review.card_id) ?? 'Unfiled';
    const bucket = deckBuckets.get(deck);
    if (bucket) bucket.push(review);
    else deckBuckets.set(deck, [review]);
  }

  const ratings: Record<1 | 2 | 3 | 4, number> = { 1: 0, 2: 0, 3: 0, 4: 0 };
  for (const review of scoped) {
    if (review.rating >= 1 && review.rating <= 4) {
      ratings[review.rating as 1 | 2 | 3 | 4] += 1;
    }
  }

  return {
    reviews: scoped.length,
    cardsReviewed: new Set(scoped.map((review) => review.card_id)).size,
    retention: retentionOf(scoped),
    averageRating: average(scoped.map((review) => review.rating)),
    averageDurationMs: average(scoped.map((review) => review.duration_ms)),
    activeDays: daily.filter((day) => day.reviews > 0).length,
    streak: computeStreak(daily, now),
    currentStreak: computeStreak(daily, now),
    daily,
    decks: [...deckBuckets.entries()]
      .map(([deck, bucket]) => ({
        deck,
        reviews: bucket.length,
        retention: retentionOf(bucket),
        averageRating: average(bucket.map((review) => review.rating)),
      }))
      .sort((a, b) => b.reviews - a.reviews),
    ratings,
  };
}

export function lifecycleDistribution(queue: QueueCard[]): LifecycleBucket[] {
  const buckets: LifecycleBucket[] = [
    { label: 'New', value: 0, state: 0, tone: 'new' },
    { label: 'Review', value: 0, state: 1, tone: 'review' },
    { label: 'Relearning', value: 0, state: 2, tone: 'relearning' },
    { label: 'Learning', value: 0, state: 3, tone: 'learning' },
  ];

  for (const card of queue) {
    const raw = card.state;
    const numeric =
      typeof raw === 'number'
        ? raw
        : typeof raw === 'string'
          ? { new: 0, review: 1, relearning: 2, learning: 3 }[raw.toLowerCase()] ?? 0
          : card.stability && card.stability > 0
            ? 1
            : 0;
    const bucket = buckets.find((entry) => entry.state === numeric) ?? buckets[0];
    bucket.value += 1;
  }
  return buckets;
}

export function dueByDeck(cards: Card[]): Map<string, number> {
  const result = new Map<string, number>();
  for (const card of cards) {
    const deck = card.deck_name ?? 'Unfiled';
    result.set(deck, (result.get(deck) ?? 0) + 1);
  }
  return result;
}

export function reviewCountByCard(reviews: Review[]): Map<number, number> {
  const result = new Map<number, number>();
  for (const review of reviews) {
    result.set(review.card_id, (result.get(review.card_id) ?? 0) + 1);
  }
  return result;
}
