import { describe, expect, it } from 'vitest';
import {
  BODY_METRICS,
  formatMeasurementValue,
  formatMetricValue,
  formatWorkoutDistance,
  formatWorkoutDuration,
  isBodyMetricKey,
  nutritionTotals,
  prLabels,
  trendArrow,
  trendTone,
} from './body';
import type { BodyMeasurement } from './types';

function measurement(overrides: Partial<BodyMeasurement> = {}): BodyMeasurement {
  return {
    id: 1,
    kind: 'weight_kg',
    value_num: null,
    value_text: null,
    unit: 'kg',
    recorded_at: '2026-11-17T08:00:00Z',
    recorded_date: '2026-11-17',
    note: null,
    meta: {},
    source: 'manual',
    external_id: null,
    ...overrides,
  };
}

describe('Body metric helpers', () => {
  it('compares a latest value with the period average', () => {
    expect(trendArrow(72.1, 73.4)).toBe('↓');
    expect(trendArrow(8.2, 7.5)).toBe('↑');
    expect(trendArrow(70, 70)).toBe('→');
    expect(trendArrow(70, null)).toBe('—');
    expect(trendArrow(Number.NaN, 70)).toBe('—');
  });

  it('treats lower weight/HR and higher HRV/sleep as improvements', () => {
    expect(trendTone('weight_kg', 72, 74)).toBe('good');
    expect(trendTone('resting_hr', 58, 55)).toBe('bad');
    expect(trendTone('hrv', 62, 58)).toBe('good');
    expect(trendTone('sleep_hours', 7.1, 7.1)).toBe('flat');
    expect(trendTone('steps', null, 8000)).toBe('none');
    expect(BODY_METRICS.hrv.label).toBe('HRV');
    expect(isBodyMetricKey('steps')).toBe(true);
    expect(isBodyMetricKey('blood_pressure')).toBe(true);
    expect(isBodyMetricKey('unknown_kind')).toBe(false);
  });

  it('formats values with sensible units and precision', () => {
    expect(formatMetricValue('weight_kg', 72.36)).toMatch(/kg/);
    expect(formatMetricValue('weight_kg', 72.36)).toMatch(/72[.,]4/);
    expect(formatMetricValue('sleep_hours', 7.75, 'h')).toMatch(/7[.,]8/);
    expect(formatMetricValue('mood', 4)).toBe('4/5');
    expect(formatMetricValue('steps', 12_345).replace(/[.,\s]/g, '')).toBe('12345');
    expect(formatMetricValue('hrv', null)).toBe('—');
  });

  it('renders workout duration, distance, PRs and measurement values', () => {
    expect(formatWorkoutDuration(45)).toBe('45 min');
    expect(formatWorkoutDuration(75)).toBe('1 h 15 m');
    expect(formatWorkoutDuration(null)).toBe('—');
    expect(formatWorkoutDistance(5200)).toBe('5.2 km');
    expect(formatWorkoutDistance(320)).toBe('320 m');
    expect(prLabels(['deadlift 120 kg'])).toEqual(['deadlift 120 kg']);
    expect(prLabels({ squat: true, bench: false })).toEqual(['squat']);
    expect(prLabels(null)).toEqual([]);
    expect(formatMeasurementValue(measurement({ value_num: 72.4 }))).toMatch(/72[.,]4/);
    expect(formatMeasurementValue(measurement({ value_text: '120/80' }))).toBe('120/80');
  });

  it('sums nutrition macros from loaded entries', () => {
    expect(
      nutritionTotals([
        { kcal: 500, protein_g: 30, carbs_g: 50, fat_g: 15 },
        { kcal: 200, protein_g: null, carbs_g: 20, fat_g: 5 },
      ]),
    ).toEqual({ kcal: 700, protein_g: 30, carbs_g: 70, fat_g: 20 });
  });
});
