# Migration Guide: Anki -> fsrsx

This guide describes migrating reviews from Anki (.apkg) to fsrsx via `apkg2fsrs`.

## Overview
1. Export deck(s) as `.apkg` from Anki.
2. Use `apkg2fsrs import` to parse all 3 APKG formats. Prefer `fsrsState` when present.
3. Fallbacks: SM-2 state conversion if `fsrsState` missing; full replay fallback if needed.
4. Normalize to FSRS review logs + card states suitable for fsrsx.
5. Validate with migration report (counts, shortcut usage, anomalies).

## State mapping notes
- Prefer native FSRS state if present (`fsrsState` shortcut). This is the most faithful path.
- If only SM-2 present, convert to initial FSRS state with explicit mapping; document approximations.
- Review history is preserved where possible; timestamps normalized to UTC.

## Validation
- Compare migrated card counts and review counts against source.
- Spot-check a sample of cards (due/stability/retrievability) against expectations.
- Use `apkg2fsrs` report output to detect unexpected fallback usage.

## Caveats
- Scheduler-specific customizations in Anki may not map 1:1.
- Leech handling and custom filters vary.
- Reaction times: imported as available; not all APKG versions expose them.
