"""Build the zip that Atrium's integrations screen installs: python build.py → dist/tasks-<version>.zip"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FILES = ["manifest.json", "main.py"]
PACKAGES = ["tasks"]


def build() -> Path:
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    out = ROOT / "dist" / f"{manifest['id']}-{manifest['version']}.zip"
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in FILES:
            z.write(ROOT / name, name)
        for package in PACKAGES:
            for path in sorted((ROOT / package).rglob("*.py")):
                z.write(path, path.relative_to(ROOT).as_posix())
    return out


if __name__ == "__main__":
    print(build())
