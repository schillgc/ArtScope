# ArtScope

![](https://img.shields.io/github/stars/schillgc/artscope?style=for-the-badge)
![](https://img.shields.io/github/license/schillgc/artscope?style=for-the-badge)
![](https://img.shields.io/pypi/v/artscope?style=for-the-badge)

# Live art market intelligence for evidence-led opportunity ranking.

ArtScope is a **local-first** art market intelligence and art-historical education system.
It surfaces prime opportunities with rigorous evidence, reports them with citation trails,
and is **not financial advice**.

---

## Mission

1. **Investment intelligence** — monitor the global art market, surface prime opportunities,
   and report them with evidence.
2. **Education** — for every work, artist, or transaction, return rigorous
   art-historical context, not just a price.
3. **Transparency** — every price fact carries `source_url` and `retrieved_at`.
   Every provenance assertion carries `checked_databases`.
   When comparables are thin, say so. Never fabricate a comparable.

---

## Table of Contents

- [Quick Start](#quick-start)
- [Installation](#installation)
- [Usage](#usage)
- [Live Data Only](#live-data-only)
- [Art Sources](#art-sources)
- [Output Contract](#output-contract)
- [Releases](#releases)
- [License](#license)

---

## Quick Start

```bash
# Install
cd artscope
python -m pip install -e .

# Run the website
.venv-ui\Scripts\python -m streamlit run streamlit_app.py --server.port 8501

# Open http://localhost:8501
```

---

## Installation

### Core Package (no third-party dependencies)

```bash
cd artscope
python -m pip install -e .
```

### Optional Overlays (choose what you need)

```bash
# Streamlit UI (required for the web interface)
python -m pip install -e ".[ui]"

# HTTP/scraping adapters (optional)
python -m pip install -e ".[net]"

# Numeric accelerators (optional)
python -m pip install -e ".[analytics]"

# Neo4j mirror (optional)
python -m pip install -e ".[graph]"

# Visual similarity (optional)
python -m pip install -e ".[vision]"

# LangGraph orchestration (optional)
python -m pip install -e ".[agents]"
```

---

## Usage

### Running the Website

```bash
# Create and activate venv (recommended)
python -m venv .venv-ui
.venv-ui\Scripts\activate

# Install UI extras
python -m pip install -e ".[ui]"

# Run the web app
.venv-ui\Scripts\python -m streamlit run streamlit_app.py --server.port 8501

# Open http://localhost:8501
```

### Programmatic API

```python
from artscope.live_listings import load_buy_now

feed = load_buy_now({"limit": 10})
for item in feed.listings:
    print(f"{item['artist']}: {item['title']} - {feed['source_label']}")
```

---

## Docker

```bash
docker build -t artscope .
docker run --rm -p 8501:8501 -v artscope-data:/data/artscope artscope
```

Or run the web app together with an optional background snapshot & digest watcher using Compose:

```bash
docker compose up -d                    # Web UI only
docker compose --profile watcher up -d  # Web UI + scheduled ledger snapshots & HTML digests
```

The image runs as an unprivileged user, stores local runs and graph data in `/data/artscope`, and exposes a Streamlit health check. Open http://localhost:8501 after startup.

---

## Live Data Only

ArtScope surfaces **only live public information**. No seed/synthetic data, no bundled snapshots.

### Data Sources

| Source | Access | Use |
|---|---|---|
| Sotheby's Buy Now index | Keyless public | Published asking prices |
| Sotheby's auction-lot index | Keyless public | Same-artist/same-medium comparables |
| Sotheby's GraphQL lot endpoint | Keyless public | Visible realized prices with buyer's premium |
| Wikidata public entity search | Open LOD | Creator authority cross-check |
| Frankfurter/ECB FX rates | Open LOD | Currency conversion |

### What's NOT Used

- ❌ Synthetic seed lots
- ❌ Illustrative comparables
- ❌ Bundled point-in-time museum snapshots
- ❌ Any data without `source_url` and `retrieved_at`

### Per-Work Display

For each opportunity the site shows:

- **Why it is ranked**: ROI score math, value-score math, and named caveats
- **Evidence**: Live source URLs and retrieval timestamps
- **Purchase guidance**: Where, when, and how to verify and buy through the seller
- **Named gaps**: Condition, provenance, legal title, shipping, taxes, returns

---

## CLI Commands

```bash
artscope doctor          # Check setup and configuration
artscope sources status  # Inspect configured adapters
artscope public-data status  # Inspect open records
artscope getty lookup --name "Rembrandt" --vocab ulan  # Query Getty open LOD
artscope museum lookup --artist "Rembrandt" --limit 5  # Query live AIC + Met CC0 APIs
artscope graph audit --artwork-id artwork:seed-rembrandt  # Provenance risk audit
artscope graph neighbors --id artist:rembrandt --direction out  # Inspect edges
artscope runs verify --run-id <run_id>  # Verify SHA-256 evidence bundle chain
artscope runs export --run-id <run_id> --format html --output brief.html  # Export research brief
artscope watchlist add --artist "Hilma af Klint" --max-price 150000 --min-drop-pct 10
artscope watchlist scan     # Detect ceiling breaches, price drops, and new anomaly flags
artscope watchlist digest --format html --output digest.html  # Shareable market digest
artscope calc breakeven --price 10000 --buyers-premium-pct 20 --tax-pct 8 --seller-commission-pct 10
artscope high-end --tier blue_chip --limit 20  # Explore $1M+ / $10M+ fine-art auction lots
artscope ledger snapshot    # Append a live public listing snapshot
artscope ledger list        # Review timestamped opportunity history
artscope ledger stats       # Summarize stored observations and anomaly counts
artscope ledger changes     # Inspect observation-over-observation price/flag deltas
artscope ledger export --format csv --output ledger.csv  # Export filtered audit trail
artscope desktop            # Launch zero-dependency native Tkinter desktop app
```

Ledger observations retain source URLs and retrieval times, published USD
estimate bands, comparable-count liquidity indicators, and anomaly flags.
Missing estimate bounds remain empty; a missing record is never filled with an
invented estimate. Liquidity labels describe visible comparable evidence, not
guaranteed resale demand.

---

## Output Contract

Any investment signal or valuation must include:

```json
{
  "entity": {"artist": "...", "title": "...", "year": "..."},
  "signal_type": "opportunity | watch | avoid | educational_only",
  "valuation": {
    "low_usd": null, "high_usd": null,
    "real_2026_usd": true, "confidence": "high | medium | low",
    "method": "..."
  },
  "provenance_risk": {"flags": [], "coverage_gaps": [], "checked_databases": []},
  "art_historical_note": ">=150 words",
  "evidence": [{"claim": "...", "source_url": "...", "retrieved_at": "..."}],
  "agent_role": "...",
  "generated_at": "ISO-8601"
}
```

---

## Roadmap

- [x] PyPI Trusted Publishing release workflow (`.github/workflows/release.yml`; awaits maintainer tag & PyPI config)
- [x] Docker container
- [x] GitHub Actions CI
- [x] Compliant MCP stdio server template (`examples/mcp_phillips_server.py`) for Phillips/Bonhams/custom feeds
- [x] Live keyless open-access museum APIs (Art Institute of Chicago + The Met v1.1) and Getty ULAN/AAT LOD
- [x] Advanced hedonic valuation diagnostics and residual-based prediction bands
- [x] Desktop application (zero-dependency Tkinter via `artscope desktop`)

---

## License

MIT License. See `LICENSE` for details.

---

## Contact

- **GitHub**: https://github.com/schillgc/ArtScope
- **Issues**: Use GitHub Issues for bugs and feature requests
- **Discussion**: Use GitHub Discussions for questions and community

---

*ArtScope: Evidence-led art-market intelligence and art-historical education.
Research and education only — not financial advice.*
