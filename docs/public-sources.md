# Free public data for ArtScope

This document records the outcome of a survey of no-cost data sources that are
applicable to ArtScope's two missions: investment intelligence with evidence,
and rigorous art-historical education. It also records why each source was or
was not integrated. "Free" here means no paid API and no bypassing of access
controls; robots, rate limits, and licenses are respected.

## Integrated (keyless, bundled, usable offline)

| Source | Endpoint | License | What ArtScope takes | Where it appears |
|---|---|---|---|---|
| Art Institute of Chicago | `https://api.artic.edu/api/v1/artworks/search` | CC0 1.0 metadata | Titles, dates, media, styles, `provenance_text`, `exhibition_history`, credit lines, IIIF image URLs | `data/public/artic_artworks.json`; Art Historian narrative + evidence; Provenance chain; Brief → Public records |
| The Met Collection API v1.1 | `https://collectionapi.metmuseum.org/public/collection/v1.1/search` and `/public/collection/v1/objects/{id}` | CC0 Open Access | Object metadata, tags/AAT URLs, constituent ULAN/Wikidata URLs, `isPublicDomain` | `data/public/met_objects.json`; Getty identifiers; Art Historian evidence |
| Wikidata | `https://www.wikidata.org/w/api.php` (search + `wbgetentities`) and `Special:EntityData/{QID}.json` | CC0 | QID, description, birth/death, movement (P135), influenced-by (P737), citizenship, enwiki URL; labels resolved in bulk | `data/public/wikidata_entities.json`; art-historical facts and evidence |
| Getty Vocabularies (ULAN/AAT) | `https://vocab.getty.edu/` identifiers captured from Met records | ODC-By 1.0 (attribution required) | ULAN/AAT IDs attached to object and tag records | Provenance `checked_databases`, Brief → Public records |

Notes:

- The Met retired `/public/collection/v1/search` on 2026-10-01 (HTTP 410). The
  refresher uses the paginated `v1.1/search` endpoint and the stable
  `v1/objects/{id}` endpoint.
- Every snapshot records `retrieved_at`, source URL, and license. Missing
  artists are recorded as named coverage gaps rather than invented records.
- No price claims are derived from these sources. Museum custody text is
  unstructured and is reported as a review-required chain entry, never clean
  title.

## Surveyed but not integrated

| Source | Endpoint / access | Why not integrated |
|---|---|---|
| Smithsonian Open Access | `https://api.si.edu/openaccess/api/v1.0/`; free key or `DEMO_KEY` (~30 requests/hour/IP) | Keyed and rate-limited; coverage is heterogeneous and not art-market specific. Available as an optional future overlay; CC0 only where `metadata_usage.access == "CC0"`. |
| Europeana | `https://api.europeana.eu/record/v2/`; `wskey` required (`apidemo` is low-volume only) | Keyed, demo key unstable for repeatable offline snapshots; per-record rights vary. |
| Rijksmuseum | `https://data.rijksmuseum.nl/` (LOD/OAI); legacy keyed collection API unreliable | Current access model changed; no stable keyless JSON endpoint verified. |
| WikiArt | `https://www.wikiart.org/en/App/...` unofficial JSON | Undocumented endpoint and copyrighted content; unsuitable as an open-data backbone. |
| Sotheby's public GraphQL | `https://www.sothebys.com/api/graphql` | Keyless but undocumented and fragile; ArtScope already has a best-effort adapter that fails closed into coverage gaps. Verified: unauthenticated POST returned 404 in this environment. |
| Christie's / Phillips / Bonhams | Public lot pages only | No free API; site terms restrict scraping. Treated as manual reference only. |
| RepOD open auction-results dataset (prints) | `https://repod.icm.edu.pl/dataset.xhtml?persistentId=doi:10.18150/AEQF8C` | Static, prints-focused XLSX; useful as a research benchmark but requires spreadsheet parsing and is not a live comparable feed. |
| Auction-price benchmark datasets (Kaggle/Zenodo, e.g. DOI `10.5281/zenodo.25207289`) | Account/keyed download; CC BY 4.0 | Aggregated band-level data, not lot-level hammer prices; license attribution overhead and no stable keyless download. |
| Commercial APIs (Artprice, ALT/FNDATA) | Paid | Outside "free" constraint. |

Conclusion: there is **no free, keyless, comprehensive realized-auction-price
API**. ArtScope therefore keeps price comparables labeled synthetic when they
come from bundled seed lots and records missing price sources as explicit
coverage gaps, rather than presenting museum metadata or market benchmarks as
hammer prices.
