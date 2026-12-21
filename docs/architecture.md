# Architecture

## Layers
1. **Sources** — adapters implementing `SourceAdapter`. The always-available
   local seed source is synthetic and labeled. Sotheby's and Christie's are
   best-effort keyless adapters; MCP stdio servers can be configured through
   `ARTSCOPE_MCP_SERVERS`.
2. **Evidence** — every run writes `~/.artscope/runs/<run_id>/` with
   `brief.json` (structured contract payload), `lots.json` (the normalized lot
   set in nominal currency), `state.json` (agent state, anomalies, source
   status, errors), and `manifest.json` (sha256 chain over those artifacts).
   Price evidence records carry `source_url` and `retrieved_at`; provenance
   records carry `checked_databases`.
3. **Normalization** — entity resolution and CPI adjustment to real 2026 USD.
   A missing sale year is recorded as a coverage gap and approximated using
   the nearest CPI year.
4. **Graph** — SQLite-backed provenance and influence graph with a
   CIDOC-CRM/PROV-O aligned ontology. Neo4j configuration is reported by
   `doctor`; the local SQLite store remains the source of truth.
5. **Agents** — five roles with disjoint responsibilities: market watcher,
   provenance researcher, valuation analyst, art historian, and curator.
6. **Synthesis** — deterministic assembly of the structured payload and
   Markdown brief, followed by contract validation. Validation issues are
   recorded as coverage gaps rather than silently discarded.

## Degradation contract
Every optional dependency and source is probed at runtime. Missing
dependencies produce `coverage_gaps` entries, never exceptions. The pipeline
runs end to end with the Python standard library alone; use `--offline` or
`ARTSCOPE_ENABLE_NETWORK=0` to skip network adapters entirely.

## Reproducibility
A run is identified by `run_id`, and its evidence bundle is hash-chained so
post-run modification is detectable. The bundle records the query, normalized
lot set, agent trace, valuation inputs and outputs, and final brief. There is
no byte-for-byte replay command in 0.1: a new run uses current source data,
CPI series, and code, so valuations can legitimately differ. To reproduce an
analysis, inspect the saved bundle and compare it against a fresh run.
