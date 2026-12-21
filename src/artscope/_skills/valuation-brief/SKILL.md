---
name: valuation-brief
description: >
  Produce a comparable-based valuation brief with confidence intervals and
  CPI-adjusted real values. Use for "what is this worth", "give me a valuation
  brief", or any investment-signal request.
allowed-tools: Read Grep Glob Bash(python:*)
disable-model-invocation: false
user-invocable: true
model: inherit
---

# Valuation Brief

## Workflow
1. Assemble the comparable set (same artist, compatible medium, within the
   market window). Record every comparable with its source URL.
2. Fit the hedonic baseline over medium, size, uniqueness, exhibition count,
   and artist tier.
3. Adjust for scarcity, exhibition count, reception arc, provenance
   cleanliness.
4. Emit `low_usd`, `high_usd`, `real_2026_usd`, `confidence`, `method`.
5. Apply the confidence rules:
   - fewer than 3 relevant comparables => `low`
   - two independent methods disagree by > 50% => `low`
   - otherwise `medium`; `high` requires agreement plus >= 8 comparables

## Prohibitions
Never fabricate a comparable. Never conflate nominal and real prices.