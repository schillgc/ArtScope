"""Legacy page disabled: website uses live public sources only."""

import streamlit as st

st.title("Live data only", anchor=False, icon=":material/public:")
st.info(
    "This page is not part of the live website. ArtScope now uses only live "
    "public sources and the live comparable evidence reached from them.",
    icon=":material/info:",
)
if st.button("Go to live ROI picks", type="primary", icon=":material/trending_up:"):
    st.switch_page("app_pages/live_picks.py")
