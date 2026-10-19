//! Reaction-time metrics (logging only; design §2.6).
//!
//! Extensions are experimental until validated (design §2.11).

/// Reaction-time statistics computed from durations.
#[derive(Debug, Clone, PartialEq)]
pub struct RtStats {
    /// Number of samples.
    pub count: usize,
    /// Mean duration in milliseconds.
    pub mean_ms: f64,
    /// 50th percentile (median) in milliseconds.
    pub p50_ms: f64,
    /// 95th percentile in milliseconds.
    pub p95_ms: f64,
    /// 99th percentile in milliseconds.
    pub p99_ms: f64,
    /// True if any duration was outside [p5, p95] band (outlier flag).
    pub has_outliers: bool,
}

/// Collector for reaction-time metrics.
#[derive(Debug, Clone, Default)]
pub struct RtMetrics {
    durations: Vec<f32>,
}

impl RtMetrics {
    /// Create a new empty collector.
    pub fn new() -> Self {
        Self::default()
    }

    /// Record a duration in milliseconds.
    pub fn record(&mut self, duration_ms: f32) {
        if duration_ms.is_finite() && duration_ms >= 0.0 {
            self.durations.push(duration_ms);
        }
    }

    /// Record multiple durations.
    pub fn record_many(&mut self, durations: &[f32]) {
        for &d in durations {
            self.record(d);
        }
    }

    /// Compute statistics. Outliers are defined as durations outside [p5, p95]
    /// band (design §2.6 says clip outliers p95 in context of RT model; for
    /// logging/metrics we flag presence).
    pub fn compute(&self) -> RtStats {
        if self.durations.is_empty() {
            return RtStats {
                count: 0,
                mean_ms: 0.0,
                p50_ms: 0.0,
                p95_ms: 0.0,
                p99_ms: 0.0,
                has_outliers: false,
            };
        }

        let mut sorted: Vec<f32> = self.durations.clone();
        sorted.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));

        let count = sorted.len();
        let mean_ms = sorted.iter().sum::<f32>() as f64 / (count as f64);

        let p50 = percentile(&sorted, 0.50);
        let p95 = percentile(&sorted, 0.95);
        let p99 = percentile(&sorted, 0.99);
        let p5 = percentile(&sorted, 0.05);

        let mut has_outliers = false;
        for &d in &sorted {
            let d_f = d as f64;
            if d_f < p5 - 1e-12 || d_f > p95 + 1e-12 {
                has_outliers = true;
                break;
            }
        }

        RtStats {
            count,
            mean_ms,
            p50_ms: p50,
            p95_ms: p95,
            p99_ms: p99,
            has_outliers,
        }
    }

    /// Clear all recorded durations.
    pub fn clear(&mut self) {
        self.durations.clear();
    }

    /// Get a copy of all durations (deterministic order not guaranteed except
    /// via compute which sorts).
    pub fn durations(&self) -> Vec<f32> {
        self.durations.clone()
    }
}

fn percentile(sorted: &[f32], p: f64) -> f64 {
    if sorted.is_empty() {
        return 0.0;
    }
    let idx = ((sorted.len() as f64) - 1.0) * p;
    let lower = idx.floor() as usize;
    let upper = idx.ceil() as usize;
    if lower == upper {
        sorted[lower] as f64
    } else {
        let weight = idx - (lower as f64);
        (sorted[lower] as f64) * (1.0 - weight) + (sorted[upper] as f64) * weight
    }
}
