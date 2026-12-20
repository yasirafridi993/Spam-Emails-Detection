"""Optional quick demo: ``streamlit run streamlit_app.py`` (pip install streamlit first)."""
from __future__ import annotations

import streamlit as st

from app import model

st.set_page_config(page_title="SpamGuard demo", page_icon="📧")
st.title("SpamGuard demo")
text = st.text_area("Email (subject and body)", height=240)
if st.button("Analyze", type="primary", disabled=not text.strip()):
    result = model.predict(text)
    (st.error if result["label"] == "spam" else st.success)(
        f"{'SPAM' if result['label'] == 'spam' else 'NOT SPAM'} — confidence {result['confidence']:.1%}"
    )
    st.progress(result["spam_probability"], text=f"Spam probability {result['spam_probability']:.1%}")
