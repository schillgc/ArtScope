---
name: art-history-note
description: >
  Write an art-historical narrative for an artist, work, or movement. Use for
  education requests and as a mandatory component of every investment signal.
allowed-tools: Read Grep Glob Bash(python:*)
disable-model-invocation: false
user-invocable: true
model: inherit
---

# Art History Note

## Workflow
1. Pull movement, period, influence network, and exhibition history from the
   knowledge graph.
2. Compose a narrative of at least 150 words covering movement context,
   position in the influence network, reception, exhibition highlights, and
   why the work matters outside its price.
3. If a verbatim reception quote is unavailable, record a coverage gap. Do not
   invent a quote.

## Prohibitions
Never assert a reception quote that is not backed by a `source_url`.