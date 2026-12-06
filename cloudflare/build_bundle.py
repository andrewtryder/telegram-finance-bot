"""Stage Cloudflare Worker modules and finance_core into build/cloudflare for Wrangler."""

from __future__ import annotations

import shutil
from pathlib import Path


def build() -> Path:
    root = Path(__file__).resolve().parent.parent
    out_dir = root / "build" / "cloudflare"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    cf_dir = root / "cloudflare"
    for src in cf_dir.rglob("*.py"):
        if src.name == "build_bundle.py" or "__pycache__" in src.parts:
            continue
        rel = src.relative_to(cf_dir)
        dest = out_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)

    core_dir = root / "finance_core"
    for src in core_dir.rglob("*.py"):
        if "__pycache__" in src.parts:
            continue
        rel = src.relative_to(root)
        dest = out_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)

    return out_dir


if __name__ == "__main__":
    build()
