---
name: curator-discovery
description: >
  Discover under-monitored works and artists via graph adjacency and visual
  similarity. Use for "what else should I look at", "who is undervalued
  relative to their influence", or portfolio-adjacent discovery.
allowed-tools: Read Grep Glob Bash(python:*)
disable-model-invocation: false
user-invocable: true
model: inherit
---

# Curator Discovery

## Workflow
1. Traverse influence and movement edges from the seed entity.
2. Rank adjacent artists by (art-historical centrality / price tier).
3. For each candidate, state the art-historical argument explicitly.
4. Optionally refine with visual similarity if the vision extra is installed.

## Prohibitions
Never confuse "cheap" with "undervalued". Every candidate carries a written
argument and at least one graph edge citation.