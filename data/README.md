# Bundled seed data

All records in this directory are **synthetic demonstration fixtures**, not
market data or verified provenance records.

- `sample_artists.json` — artist nodes for the offline graph. The second
  `Hilma af Klint` entry is an intentional duplicate used to exercise entity
  resolution; `artscope init` keeps the first record by normalized name.
- `sample_lots.json` — synthetic auction lots with `synthetic: true` and
  `local://seed/...` source URLs. Every derived valuation is labeled
  illustrative and cannot produce a high-confidence investment signal.
- `cpi_series.csv` — approximate CPI values used only to convert nominal USD
  to real 2026 USD. The 2026 value is an estimate; replace it with an
  authoritative series before relying on the result.

Provenance custody chains created from these fixtures are also synthetic and
recorded with `synthetic: true` on each edge. They exist so the provenance
agent can be exercised offline, not to assert real ownership history.

## `public/` — real open records (not synthetic)

The `public/` directory is different from the fixtures above. It holds real
records fetched from free, keyless sources and is bundled so the pipeline can
cite them while offline:

- `artic_artworks.json` — Art Institute of Chicago metadata (CC0), including
  `provenance_text` and `exhibition_history`.
- `met_objects.json` — The Met Open Access object records (CC0), including
  Getty ULAN/AAT identifiers captured from authority links.
- `wikidata_entities.json` — Wikidata entity facts and resolved labels (CC0).
- `sources.json` — retrieval timestamp, licenses, record counts, and named
  coverage gaps for artists with no matching public record.

Refresh with `python scripts/fetch_public_data.py` or
`artscope public-data refresh`. Getty identifiers are used with attribution
(ODC-By 1.0). None of these records contains hammer prices; a missing price is
reported as a coverage gap rather than inferred. Museum custody text is
unstructured and requires human review — it is never clean title.
