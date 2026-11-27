r"""(Re)build runs/<run_id>/final_report.md from the run's artifacts.

Example (PowerShell):
    .venv\Scripts\python scripts/make_report.py runs/<run_id>
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from forgeai.reporting import write_report  # noqa: E402

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        raise SystemExit(2)
    print(write_report(sys.argv[1]))
