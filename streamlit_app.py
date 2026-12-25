"""ArtScope Streamlit entry point.

Run from the ``artscope/`` directory with the dedicated UI environment::

    .venv-ui/Scripts/python.exe -m streamlit run streamlit_app.py

The core package remains dependency-free; this entry point and ``ui/`` are the
only parts that require Streamlit and pandas.
"""

from __future__ import annotations

import streamlit as st

st.set_page_config(
    layout="wide",
    initial_sidebar_state="expanded",
    menu_items={
        "About": (
            "ArtScope shows live public art-market opportunities with source "
            "links, retrieval times, comparable benchmarks, and purchase guidance. "
            "Research and education only — not financial advice."
        ),
    },
)

# PIL may fail to load _imaging DLL on some environments
try:
    from PIL import Image  # noqa: F401
    _PIL_AVAILABLE = True
except ImportError:
    _PIL_AVAILABLE = False

st.sidebar.title("ArtScope")
st.sidebar.caption("Live public art-market intelligence")
st.sidebar.markdown(
    "All opportunity rankings on this site use live public sources and the live "
    "comparable evidence reached from them. No synthetic seed lots, illustrative "
    "prices, or bundled point-in-time snapshots are used in rankings."
)
st.sidebar.caption("Research and education only — not financial advice.")

nav = st.navigation(
    [
        st.Page(
            "app_pages/overview.py",
            title="Overview",
            icon=":material/dashboard:",
            help="See the strongest live ROI opportunity and the live source trail.",
        ),
        st.Page(
            "app_pages/opportunities.py",
            title="Best current ROI opportunities",
            icon=":material/star:",
            default=False,
            help="See live public asks ranked against live comparable benchmarks, with purchase guidance.",
        ),
        st.Page(
            "app_pages/live_picks.py",
            title="Live ROI picks",
            icon=":material/trending_up:",
            default=False,
            help="Inspect every live opportunity's score math, evidence, sources, and purchase path.",
        ),
        st.Page(
            "app_pages/high_end.py",
            title="Blue-chip & trophy art",
            icon=":material/diamond:",
            default=False,
            help="Explore major ($500k+), blue-chip ($1M+), and trophy ($10M+) fine-art auction lots with nominal + USD estimates.",
        ),
        st.Page(
            "app_pages/ledger.py",
            title="Opportunity ledger",
            icon=":material/inventory_2:",
            default=False,
            help="Browse timestamped listing observations, estimate bands, liquidity evidence, and anomaly flags.",
        ),
        st.Page(
            "app_pages/watchlist.py",
            title="Watchlist & alerts",
            icon=":material/notifications_active:",
            default=False,
            help="Manage watched artists, inspect alerts, export digests, and calculate all-in break-even costs.",
        ),
        st.Page(
            "app_pages/museum.py",
            title="Museum & authority lookup",
            icon=":material/museum:",
            default=False,
            help="Cross-check artists and mediums live against Art Institute of Chicago, The Met v1.1, and Getty Vocabularies.",
        ),
        st.Page(
            "app_pages/portfolio.py",
            title="Collection portfolio",
            icon=":material/palette:",
            default=False,
            help="Track local private holdings, cost basis, provenance status, and live ledger marks.",
        ),
    ]
)
nav.run()
