//! Sibling-aware interleaving for session ordering (design §2.5).
//!
//! Extensions are experimental until validated (design §2.11).

use crate::types::CardState;

/// A candidate entry for session ordering.
#[derive(Debug, Clone, PartialEq)]
pub struct InterleavedEntry {
    /// Unique card identifier.
    pub card_id: i64,
    /// Sibling grouping key (e.g., note id).
    pub sibling_key: Option<String>,
    /// Priority bucket (lower is higher priority). Callers may assign based on
    /// due/learning/relearning state.
    pub priority: i32,
    /// Due timestamp in epoch milliseconds (or 0 if not due).
    pub due_at: i64,
    /// Stability for tie-breaking (higher better).
    pub stability: f64,
    /// Card state summary (for stats).
    pub state: CardState,
}

/// Deterministic interleaver that avoids placing siblings within a cooldown
/// window of each other.
pub trait Interleaver {
    /// Produce a deterministic session order from candidates.
    fn interleave(&self, candidates: &[InterleavedEntry]) -> Vec<InterleavedEntry>;
}

/// Default sibling-aware interleaver.
#[derive(Debug, Clone, PartialEq)]
pub struct SiblingInterleaver {
    /// Minimum number of positions between siblings (default 3).
    pub sibling_cooldown: usize,
}

impl Default for SiblingInterleaver {
    fn default() -> Self {
        Self {
            sibling_cooldown: 3,
        }
    }
}

impl SiblingInterleaver {
    /// Create a new interleaver with the given cooldown.
    pub fn new(sibling_cooldown: usize) -> Self {
        Self { sibling_cooldown }
    }
}

impl Interleaver for SiblingInterleaver {
    fn interleave(&self, candidates: &[InterleavedEntry]) -> Vec<InterleavedEntry> {
        if candidates.is_empty() {
            return Vec::new();
        }

        let mut remaining: Vec<InterleavedEntry> = candidates.to_vec();
        // Deterministic sort key: priority asc, due_at asc, stability desc, card_id asc
        remaining.sort_by(|a, b| {
            a.priority
                .cmp(&b.priority)
                .then(a.due_at.cmp(&b.due_at))
                .then(b.stability.partial_cmp(&a.stability).unwrap_or(std::cmp::Ordering::Equal))
                .then(a.card_id.cmp(&b.card_id))
        });

        let mut result: Vec<InterleavedEntry> = Vec::with_capacity(remaining.len());
        let mut last_sibling_pos: std::collections::HashMap<String, usize> = std::collections::HashMap::new();

        while !remaining.is_empty() {
            let mut best_idx: Option<usize> = None;
            let mut best_feasibility: i32 = i32::MAX; // smaller is better (earlier feasible)
            let mut best_key: (i32, i32, i64, i64) = (i32::MAX, i32::MAX, i64::MAX, i64::MAX); // for tie-break on remaining

            for (i, entry) in remaining.iter().enumerate() {
                // Compute feasibility: how many positions away from last sibling?
                let feasibility = if let Some(ref key) = entry.sibling_key {
                    if let Some(&last_pos) = last_sibling_pos.get(key) {
                        let gap = result.len().saturating_sub(last_pos);
                        if gap < self.sibling_cooldown {
                            (self.sibling_cooldown as i32) - (gap as i32)
                        } else {
                            0
                        }
                    } else {
                        0
                    }
                } else {
                    0
                };

                // Key for selecting among feasible (or least infeasible)
                let candidate_key = (feasibility, entry.priority, entry.due_at, entry.card_id);
                if best_idx.is_none() {
                    best_idx = Some(i);
                    best_feasibility = feasibility;
                    best_key = candidate_key;
                    continue;
                }
                if feasibility < best_feasibility
                    || (feasibility == best_feasibility && candidate_key < best_key)
                {
                    best_idx = Some(i);
                    best_feasibility = feasibility;
                    best_key = candidate_key;
                }
            }

            let idx = best_idx.unwrap();
            let entry = remaining.remove(idx);
            let pos = result.len();
            if let Some(ref key) = entry.sibling_key {
                last_sibling_pos.insert(key.clone(), pos);
            }
            result.push(entry);
        }

        result
    }
}
