"""Entry point for the PUBLIC SHOWCASE deployment (Streamlit Community Cloud, Docker).

It runs the same ForgeAI UI (`forgeai/ui/app.py`) with `FORGEAI_SHOWCASE_MODE=true` unless the
environment already sets the variable: committed demo runs only, factory execution and live
chat disabled, no model required. `showcase/requirements.txt` (next to this file) holds the
lightweight dependencies the read-only pages need.

Local full mode is unchanged: `python -m streamlit run forgeai/ui/app.py`.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("FORGEAI_SHOWCASE_MODE", "true")

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from forgeai.ui.app import main  # noqa: E402

main()
