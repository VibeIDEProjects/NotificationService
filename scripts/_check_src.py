"""Сводка по src/: количество файлов, наличие кириллицы."""
from __future__ import annotations
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
exts = {".py", ".php", ".md"}
counts = {".py": 0, ".php": 0, ".md": 0}
empty = 0
total_cyrillic = 0

for p in sorted((ROOT / "src").rglob("*")):
    if not p.is_file():
        continue
    if p.suffix not in exts:
        continue
    counts[p.suffix] = counts.get(p.suffix, 0) + 1
    if p.stat().st_size == 0:
        empty += 1
    try:
        text = p.read_text(encoding="utf-8")
        total_cyrillic += sum(1 for c in text if "Ѐ" <= c <= "ӿ")
    except UnicodeDecodeError:
        pass

print(f"Python: {counts['.py']}, PHP: {counts['.php']}, MD: {counts['.md']}, empty: {empty}")
print(f"Cyrillic chars in src/: {total_cyrillic}")
