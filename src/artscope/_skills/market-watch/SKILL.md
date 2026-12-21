---
name: market-watch
description: >
  Monitor the global art market for prime investment opportunities. Use when
  the user asks what is undervalued, what to watch, or for auction monitoring
  of a specific artist or segment. NOT for pure art-history questions.
allowed-tools: Read Grep Glob Bash(python:*)
disable-model-invocation: false
user-invocable: true
model: inherit
---

# Market Watch

## When to use
"What art is undervalued right now?", "Monitor [artist] for upcoming auction
opportunities", "What should I be watching this month?"

## Workflow
1. Resolve the artist or segment against the knowledge graph; record ambiguous
   matches instead of silently picking one.
2. Query all registered sources through the registry. Keyless first. Record the
   `access_status` of every source that returns nothing.
3. Build opportunity ledger entries: source, lot, estimate band, realized
   price, sale date, anomaly flags.
4. Emit anomaly flags for: estimate gap > 40%, passed-in lots, volume spikes,
   provenance risk flags.

## Output
A list of ledger entries plus an anomaly summary. Every entry carries
`source_url` and `retrieved_at`. Absences are recorded as `coverage_gaps`.

## Failure modes
| Failure | Guard |
|---|---|
| Silent source failure | Every source records `access_status` even on empty |
| Fabricated realized price | `hammer` may be null; never estimated |
| Anomaly without evidence | Flag carries the triggering numbers |