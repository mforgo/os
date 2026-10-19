//! Reaction-time metrics tests (design §2.6).

use fsrsx_core::{RtMetrics, RtStats};

#[test]
fn rt_metrics_basic() {
    let mut rt = RtMetrics::new();
    rt.record_many(&[100.0, 200.0, 300.0, 400.0, 500.0]);
    let stats = rt.compute();
    assert_eq!(stats.count, 5);
    assert!(stats.mean_ms > 0.0);
    assert!(stats.p50_ms > 0.0);
    assert!(stats.p95_ms > 0.0);
    assert!(stats.p99_ms > 0.0);
}

#[test]
fn rt_metrics_empty() {
    let rt = RtMetrics::new();
    let stats = rt.compute();
    assert_eq!(stats, RtStats {
        count: 0,
        mean_ms: 0.0,
        p50_ms: 0.0,
        p95_ms: 0.0,
        p99_ms: 0.0,
        has_outliers: false,
    });
}

#[test]
fn rt_metrics_outliers_flag() {
    let mut rt = RtMetrics::new();
    // Add values with clear outliers relative to distribution
    let mut vals = vec![100.0f32; 20];
    vals.push(10000.0); // outlier
    vals.push(50.0); // potential outlier
    rt.record_many(&vals);
    let stats = rt.compute();
    assert!(stats.count > 0);
    // Outlier flag is set if any outside [p5,p95] band
    assert!(stats.has_outliers);
}

#[test]
fn rt_metrics_deterministic() {
    let mut rt1 = RtMetrics::new();
    let mut rt2 = RtMetrics::new();
    let data = [150.0, 250.0, 350.0, 450.0, 550.0, 650.0, 750.0];
    rt1.record_many(&data);
    rt2.record_many(&data);
    assert_eq!(rt1.compute(), rt2.compute());
}
