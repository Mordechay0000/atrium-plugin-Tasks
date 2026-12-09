"""The plugin's tests run against the SDK of a real Atrium checkout, not a copy that could drift.

`ATRIUM_SDK` points at the folder holding `atrium_sdk.py`; without it a sibling `atrium-backend`
checkout is looked for. Tests that need the SDK are skipped when neither is there.
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_candidates = [os.environ.get("ATRIUM_SDK", ""), str(ROOT.parent / "atrium-backend" / "server" / "atrium" / "integrations" / "sdk")]
for folder in _candidates:
    if folder and (Path(folder) / "atrium_sdk.py").is_file():
        sys.path.insert(0, folder)
        break
