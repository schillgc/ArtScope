---
name: provenance-audit
description: >
  Analyze the custody chain of a work and flag named risk windows. Use when a
  lot is flagged, when provenance is asked about, or before emitting a
  high-confidence signal.
allowed-tools: Read Grep Glob Bash(python:*)
disable-model-invocation: false
user-invocable: true
model: inherit
---

# Provenance Audit

## Workflow
1. Retrieve the custody chain from the graph.
2. Detect named risk windows: Nazi-era 1933-1945, colonial-era extraction,
   dealer-fraud windows, custody gaps longer than 20 years.
3. Return `flags`, `coverage_gaps`, and `checked_databases`.

## Governing rule
A gap is returned as a gap. The output schema has no "clean" field.

## Failure modes
| Failure | Guard |
|---|---|
| Gap read as clean title | Output schema has no `clean` field |
| Unchecked database omitted | `checked_databases` is mandatory |