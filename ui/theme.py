"""Visual polish for the live-only ArtScope website."""

from __future__ import annotations

import streamlit as st

STYLE = """
<style>
.stApp {
  background:
    radial-gradient(1200px 500px at 10% -10%, rgba(180, 83, 9, 0.12), transparent 60%),
    radial-gradient(900px 420px at 90% 0%, rgba(15, 118, 110, 0.10), transparent 55%),
    linear-gradient(180deg, var(--st-background-color) 0%, var(--st-secondary-background-color) 100%);
}
.block-container { max-width: 1380px; padding-top: 1.2rem; }
.hero {
  padding: 1.4rem 1.5rem;
  border: 1px solid var(--st-border-color);
  border-radius: 1.25rem;
  background: linear-gradient(135deg, rgba(180,83,9,.10), rgba(255,255,255,0.0) 45%), var(--st-secondary-background-color);
  box-shadow: 0 10px 30px rgba(31,26,23,.04);
  margin-bottom: 1rem;
}
.hero-kicker {
  color: var(--st-primary-color);
  font-size: .78rem;
  font-weight: 700;
  letter-spacing: .12em;
  text-transform: uppercase;
  margin-bottom: .35rem;
}
.hero-title {
  font-family: var(--st-heading-font, serif);
  font-size: clamp(2rem, 4vw, 3.4rem);
  line-height: 1.02;
  font-weight: 700;
  margin: 0 0 .45rem 0;
}
.hero-sub {
  font-size: 1.02rem;
  max-width: 62rem;
  opacity: .92;
}
.hero-note {
  margin-top: .8rem;
  font-size: .88rem;
  opacity: .8;
}
.art-card {
  border: 1px solid var(--st-border-color);
  border-radius: 1rem;
  background: var(--st-background-color);
  padding: .25rem;
}
.small-muted { opacity: .75; font-size: .86rem; }
[data-testid="stMetric"] {
  background: var(--st-background-color);
  border-radius: 1rem;
}
[data-testid="stDataFrame"] { border-radius: 1rem; overflow: hidden; }
.stLinkButton > a { font-weight: 600; }
</style>
"""


def inject_style() -> None:
    """Apply shared visual styling once per page render."""
    st.markdown(STYLE, unsafe_allow_html=True)


def hero(kicker: str, title: str, body: str, note: str = "") -> None:
    """Render a large editorial hero."""
    note_html = f'<div class="hero-note">{note}</div>' if note else ""
    st.markdown(
        f"""
<div class="hero">
  <div class="hero-kicker">{kicker}</div>
  <div class="hero-title">{title}</div>
  <div class="hero-sub">{body}</div>
  {note_html}
</div>
""",
        unsafe_allow_html=True,
    )
