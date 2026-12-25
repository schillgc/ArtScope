# Source Matrix

| Source | Access status | Auth | Wired in 0.1 | Notes |
|---|---|---|---|---|
| Local seed dataset | `local_seed` | none | yes | Bundled, synthetic, clearly flagged |
| Sotheby's GraphQL | `public_access` | none | yes (network on) | Keyless public endpoint; may change |
| Christie's sold lots | `public_access` | none | yes (network on) | Best-effort HTML probe; rate-limited |
| MCP stdio servers (Phillips, Bonhams, etc.) | `public_access` | varies per server | yes, opt-in | Configure with `ARTSCOPE_MCP_SERVERS` |
| Neo4j provenance graph | `licensed_access` | optional | planned mirror | Local SQLite fallback always available |
| Getty Vocabularies (ULAN/AAT) | `public_access` | none | yes (network on) | Keyless SPARQL LOD client (`src/artscope/sources/getty.py`), ODC-By 1.0 |
| Art Institute of Chicago API | `public_access` | none | yes (network on) | Keyless CC0 REST client (`src/artscope/sources/museum_live.py`) |
| The Met Open Access v1.1 API | `public_access` | none | yes (network on) | Keyless CC0 REST client (`src/artscope/sources/museum_live.py`) |

Access status values: `public_access`, `auth_required`, `licensed_access`,
`blocked`, `price_hidden`, `local_seed`.

A response that relies on a `price_hidden` source must label the valuation as
incomplete. An unavailable source records a named coverage gap; it is never
silently substituted with fabricated records.
