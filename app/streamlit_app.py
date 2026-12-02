"""WorldVision · Streamlit entry point.

streamlit run app/streamlit_app.py
"""

import streamlit as st

st.set_page_config(page_title="WorldVision", page_icon="🌍", layout="wide")

pages = [
    st.Page("views/live_map.py", title="Live map", icon="🌍", default=True),
    st.Page("views/dashboard.py", title="Dashboard", icon="📊"),
    st.Page("views/instability.py", title="Instability index", icon="📈"),
]
# Pages live in views/, not pages/: a pages/ folder enables Streamlit's legacy
# multipage mode, which clashes with st.navigation.
st.navigation(pages).run()
