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
  telemetry: TelemetrySummary;
}

export interface LatencyBucket {
  label: string;
  reviews: number;
  retention: number | null;
  avgRevealMs: number | null;
  avgRateMs: number | null;
}

export interface SessionPosBucket {
  label: string;
  reviews: number;
  retention: number | null;
}

export interface ConfidenceBucket {
  label: string;
  confidence: number;
  reviews: number;
  retention: number | null;
}

export interface TelemetrySummary {
  withTelemetry: number;
  avgRevealMs: number | null;
  avgRateMs: number | null;
  latencyBuckets: LatencyBucket[];
  sessionPosition: SessionPosBucket[];
  confidence: ConfidenceBucket[];
  withConfidence: number;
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

export function analyzeTelemetry(reviews: Review[]): TelemetrySummary {
  const withReveal = reviews.filter((r) => typeof r.reveal_ms === 'number' && r.reveal_ms >= 0);
  const withTelemetry = withReveal.length;
  const avgRevealMs = average(withReveal.map((r) => r.reveal_ms as number));
  const avgRateMs = average(reviews.filter((r) => typeof r.rate_ms === 'number').map((r) => r.rate_ms as number));

  const latencyDefs: Array<[string, (ms: number) => boolean]> = [
    ['<2s', (ms) => ms < 2000],
    ['2-5s', (ms) => ms >= 2000 && ms < 5000],
    ['5-10s', (ms) => ms >= 5000 && ms < 10000],
    ['10s+', (ms) => ms >= 10000],
  ];
  const latencyBuckets: LatencyBucket[] = latencyDefs.map(([label, pred]) => {
    const bucket = withReveal.filter((r) => pred(r.reveal_ms as number));
    return {
      label,
      reviews: bucket.length,
      retention: retentionOf(bucket),
      avgRevealMs: average(bucket.map((r) => r.reveal_ms as number)),
      avgRateMs: average(bucket.filter((r) => typeof r.rate_ms === 'number').map((r) => r.rate_ms as number)),
    };
  });

  const posDefs: Array<[string, (p: number) => boolean]> = [
    ['1-5', (p) => p < 5],
    ['6-10', (p) => p >= 5 && p < 10],
    ['11-20', (p) => p >= 10 && p < 20],
    ['21+', (p) => p >= 20],
  ];
  const withPos = reviews.filter((r) => typeof r.session_pos === 'number' && (r.session_pos as number) >= 0);
  const sessionPosition: SessionPosBucket[] = posDefs.map(([label, pred]) => {
    const bucket = withPos.filter((r) => pred(r.session_pos as number));
    return { label, reviews: bucket.length, retention: retentionOf(bucket) };
  });

  const confDefs: Array<[string, number]> = [['Guess', 1], ['Unsure', 2], ['Sure', 3]];
  const withConfidenceRows = reviews.filter((r) => r.confidence === 1 || r.confidence === 2 || r.confidence === 3);
  const confidence: ConfidenceBucket[] = confDefs.map(([label, value]) => {
    const bucket = withConfidenceRows.filter((r) => r.confidence === value);
    return { label, confidence: value, reviews: bucket.length, retention: retentionOf(bucket) };
  });

  return { withTelemetry, avgRevealMs, avgRateMs, latencyBuckets, sessionPosition, confidence, withConfidence: withConfidenceRows.length };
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
    telemetry: analyzeTelemetry(scoped),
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

export interface ProblemCard {
  card: Card;
  score: number;
  reasons: string[];
  recentRetention: number | null;
  avgRevealMs: number | null;
  againRate: number | null;
}

export function findProblemCards(cards: Card[], reviews: Review[], limit = 12): ProblemCard[] {
  const byCard = new Map<number, Review[]>();
  for (const r of reviews) {
    const a = byCard.get(r.card_id);
    if (a) a.push(r); else byCard.set(r.card_id, [r]);
  }
  const out: ProblemCard[] = [];
  for (const card of cards) {
    const rs = (byCard.get(card.id) ?? []).slice().sort((a, b) => a.review_time - b.review_time);
    if (rs.length === 0 && (card.reps ?? 0) === 0) continue;
    const reasons: string[] = [];
    let score = 0;
    const lapses = card.lapses ?? 0;
    const reps = card.reps ?? rs.length;
    const stability = card.stability ?? 0;
    const recent = rs.slice(-8);
    const recentRetention = retentionOf(recent);
    const again = recent.filter((r) => r.rating === 1).length;
    const againRate = recent.length ? again / recent.length : null;
    const revealVals = recent.filter((r) => typeof r.reveal_ms === 'number').map((r) => r.reveal_ms as number);
    const avgRevealMs = average(revealVals);
    const wrongSlow = recent.filter((r) => r.rating === 1 && typeof r.reveal_ms === 'number' && (r.reveal_ms as number) >= 8000).length;

    if (lapses >= 5) { score += 3; reasons.push(`${lapses} lapses`); }
    else if (lapses >= 3) { score += 2; reasons.push(`${lapses} lapses`); }
    if (reps >= 5 && stability > 0 && stability < 2) { score += 2; reasons.push(`low stability ${stability.toFixed(1)}d`); }
    if (recent.length >= 4 && recentRetention !== null && recentRetention < 0.6) { score += 2; reasons.push(`${Math.round(recentRetention * 100)}% recent retention`); }
    if (againRate !== null && recent.length >= 3 && againRate >= 0.4) { score += 2; reasons.push(`${Math.round(againRate * 100)}% Again`); }
    if (wrongSlow >= 2) { score += 1; reasons.push('slow wrong answers'); }
    if (card.last_rating === 1) { score += 1; reasons.push('last rating Again'); }

    if (score >= 3 && reasons.length) {
      out.push({ card, score, reasons, recentRetention, avgRevealMs, againRate });
    }
  }
  out.sort((a, b) => b.score - a.score || (b.card.lapses ?? 0) - (a.card.lapses ?? 0));
  return out.slice(0, limit);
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
