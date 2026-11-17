/** Pure Body-domain helpers: labels, unit formatting, trend direction, totals. */

import type { BodyMeasurement, BodyNutritionEntry, BodyPr } from './types';

/** Seeded measurement kinds from design/10 §10.10 (the server also allows custom kinds). */
export const BODY_METRIC_KEYS = [
  'weight_kg',
  'sleep_hours',
  'mood',
  'energy',
  'steps',
  'resting_hr',
  'hrv',
  'blood_pressure',
] as const;

export type BodyMetricKey = (typeof BODY_METRIC_KEYS)[number];

interface MetricFormat {
  label: string;
  unit: string;
  decimals: number;
  lowerIsBetter: boolean;
}

/** Display metadata for the seven metrics surfaced by GET /body/summary. */
export const BODY_METRICS: Record<Exclude<BodyMetricKey, 'blood_pressure'>, MetricFormat> = {
  weight_kg: { label: 'Váha', unit: 'kg', decimals: 1, lowerIsBetter: true },
  sleep_hours: { label: 'Spánek', unit: 'h', decimals: 1, lowerIsBetter: false },
  mood: { label: 'Nálada', unit: '/5', decimals: 0, lowerIsBetter: false },
  energy: { label: 'Energie', unit: '/5', decimals: 0, lowerIsBetter: false },
  steps: { label: 'Kroky', unit: '', decimals: 0, lowerIsBetter: false },
  resting_hr: { label: 'Resting HR', unit: 'bpm', decimals: 0, lowerIsBetter: true },
  hrv: { label: 'HRV', unit: 'ms', decimals: 0, lowerIsBetter: false },
};

export function isBodyMetricKey(kind: string): kind is BodyMetricKey {
  return (BODY_METRIC_KEYS as readonly string[]).includes(kind);
}

/** Compare a latest value with its period average, e.g. `trendArrow(72.1, 73.4) === '↓'`. */
export function trendArrow(
  current: number | null | undefined,
  baseline: number | null | undefined,
  epsilon = 0.001,
): '↑' | '↓' | '→' | '—' {
  if (current == null || baseline == null) return '—';
  if (!Number.isFinite(current) || !Number.isFinite(baseline)) return '—';
  if (Math.abs(current - baseline) <= epsilon) return '→';
  return current > baseline ? '↑' : '↓';
}

/** Colour an arrow by whether the direction helps for that metric (weight/HR: lower is better). */
export function trendTone(
  key: Exclude<BodyMetricKey, 'blood_pressure'>,
  current: number | null | undefined,
  baseline: number | null | undefined,
): 'good' | 'bad' | 'flat' | 'none' {
  const arrow = trendArrow(current, baseline);
  if (arrow === '—') return 'none';
  if (arrow === '→') return 'flat';
  const format = BODY_METRICS[key];
  const improving = arrow === '↑' ? !format.lowerIsBetter : format.lowerIsBetter;
  return improving ? 'good' : 'bad';
}

/** Unit-aware display of a summary value; falls back to the metric's default unit. */
export function formatMetricValue(
  key: Exclude<BodyMetricKey, 'blood_pressure'>,
  value: number | null | undefined,
  unit?: string | null,
): string {
  if (value == null || !Number.isFinite(value)) return '—';
  const format = BODY_METRICS[key];
  const number = new Intl.NumberFormat(undefined, {
    minimumFractionDigits: format.decimals,
    maximumFractionDigits: format.decimals,
  }).format(value);
  const suffix = unit?.trim() || format.unit;
  if (!suffix) return number;
  return suffix.startsWith('/') ? `${number}${suffix}` : `${number} ${suffix}`;
}

export function formatWorkoutDuration(minutes: number | null | undefined): string {
  if (minutes == null || !Number.isFinite(minutes)) return '—';
  if (minutes < 60) return `${Math.round(minutes)} min`;
  const hours = Math.floor(minutes / 60);
  const rest = Math.round(minutes - hours * 60);
  return rest > 0 ? `${hours} h ${String(rest).padStart(2, '0')} m` : `${hours} h`;
}

export function formatWorkoutDistance(meters: number | null | undefined): string {
  if (meters == null || !Number.isFinite(meters)) return '—';
  if (meters >= 1000) return `${(meters / 1000).toFixed(1)} km`;
  return `${Math.round(meters)} m`;
}

/** Numeric measurements use value_num; BP and other text kinds use value_text. */
export function formatMeasurementValue(measurement: BodyMeasurement): string {
  if (measurement.value_num != null && Number.isFinite(measurement.value_num)) {
    return new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(
      measurement.value_num,
    );
  }
  return measurement.value_text?.trim() || '—';
}

/** PRs arrive as `string[]` or as an object whose truthy keys are the records. */
export function prLabels(pr: BodyPr): string[] {
  if (Array.isArray(pr)) return pr.filter((item) => typeof item === 'string' && item.trim());
  if (pr && typeof pr === 'object') {
    return Object.keys(pr).filter((key) => Boolean(pr[key]));
  }
  return [];
}

export interface BodyNutritionTotals {
  kcal: number;
  protein_g: number;
  carbs_g: number;
  fat_g: number;
}

/** Totals over the currently loaded entries; the summary endpoint supplies the same fields. */
export function nutritionTotals(
  entries: Pick<BodyNutritionEntry, 'kcal' | 'protein_g' | 'carbs_g' | 'fat_g'>[],
): BodyNutritionTotals {
  return entries.reduce<BodyNutritionTotals>(
    (totals, entry) => ({
      kcal: totals.kcal + (entry.kcal ?? 0),
      protein_g: totals.protein_g + (entry.protein_g ?? 0),
      carbs_g: totals.carbs_g + (entry.carbs_g ?? 0),
      fat_g: totals.fat_g + (entry.fat_g ?? 0),
    }),
    { kcal: 0, protein_g: 0, carbs_g: 0, fat_g: 0 },
  );
}
