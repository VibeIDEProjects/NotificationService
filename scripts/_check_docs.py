"""Безопасная проверка размеров файлов в docs/."""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"

for p in sorted(DOCS.rglob("*")):
    if p.is_file():
        rel = p.relative_to(DOCS)
        print(f"{p.stat().st_size:>8}  {rel}")
