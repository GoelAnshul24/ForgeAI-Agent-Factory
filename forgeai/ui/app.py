"""ForgeAI Streamlit UI (entry point).

Launch from the repository root:

    .venv\\Scripts\\python -m streamlit run forgeai/ui/app.py --server.address localhost

Public showcase (read-only): `showcase/streamlit_app.py` or `FORGEAI_SHOWCASE_MODE=true`.

The UI is a thin layer over the existing factory: results come from run artifacts, the Factory
page starts `pipeline.run_factory`, and Chat uses the generic `runtime.Agent`.
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:  # `streamlit run` puts only this file's folder on sys.path
    sys.path.insert(0, str(_ROOT))

import streamlit as st  # noqa: E402

from forgeai.ui import theme, views  # noqa: E402


def main() -> None:
    """Configure the page and route to the selected view."""
    st.set_page_config(page_title="ForgeAI", layout="wide", initial_sidebar_state="expanded")
    theme.apply()
    pages = {
        "Home": [
            st.Page(views.overview_page, title="Overview", url_path="overview", default=True),
            st.Page(views.demo_results_page, title="Demo results", url_path="demos"),
        ],
        "Build": [
            st.Page(views.factory_page, title="Agent factory", url_path="factory"),
        ],
        "Inspect": [
            st.Page(views.inspector_page, title="Run inspector", url_path="inspector"),
            st.Page(views.chat_page, url_path="chat",
                    title="Agent examples" if views.B.showcase_mode() else "Chat with an agent"),
            st.Page(views.compare_page, title="Compare runs", url_path="compare"),
            st.Page(views.artifacts_page, title="Artifact explorer", url_path="artifacts"),
            st.Page(views.system_page, title="System status", url_path="system"),
        ],
    }
    names = ["overview", "demos", "factory", "inspector", "chat", "compare", "artifacts",
             "system"]
    views.PAGES.update(zip(names, [pg for group in pages.values() for pg in group]))
    nav = st.navigation(pages)
    views.sidebar()
    nav.run()


if __name__ == "__main__":  # `streamlit run` executes this file as __main__
    main()
