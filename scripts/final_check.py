"""Final validation."""

import ast
import json
import pathlib
import sys

import yaml

base = pathlib.Path(r"d:\Projects\VibeCode\VibeIDEProjects\projects\NotificationService")

# 1) Empty files (excluding system / caches)
empty = []
for f in base.rglob("*"):
    if not f.is_file():
        continue
    if any(seg in str(f) for seg in ("__pycache__", ".vibe", ".venv", "node_modules")):
        continue
    # Python package markers may legitimately be 0-byte (implicit namespace package).
    if f.name == "__init__.py":
        continue
    if f.stat().st_size == 0:
        empty.append(f)

# 2) Python syntax
py_errors = []
py_files = []
for f in (base / "src" / "python").rglob("*.py"):
    if any(seg in str(f) for seg in ("__pycache__", ".venv")):
        continue
    py_files.append(f)
    try:
        ast.parse(f.read_text(encoding="utf-8"))
    except SyntaxError as e:
        py_errors.append(f"{f}: {e}")

# 3) OpenAPI yaml
yaml_data = None
yaml_err = ""
try:
    with (base / "docs" / "openapi.yaml").open(encoding="ascii") as fp:
        yaml_data = yaml.safe_load(fp)
except Exception as e:
    yaml_err = str(e)

# 4) Postman JSON
pm_data = None
pm_err = ""
try:
    with (base / "docs" / "postman-collection.json").open(encoding="ascii") as fp:
        pm_data = json.load(fp)
except Exception as e:
    pm_err = str(e)

php_files = list((base / "src" / "laravel").rglob("*.php"))
md_files = list((base / "docs").rglob("*.md"))

print("=== Final state ===")
print(f"Python files: {len(py_files)}, syntax errors: {len(py_errors)}")
print(f"PHP files:    {len(php_files)}")
print(f"MD files:     {len(md_files)}")
print(f"Empty files:  {len(empty)}")
for e in empty:
    print(f"  - {e.relative_to(base)}")
for e in py_errors:
    print(f"  SYNTAX: {e}")
if yaml_err:
    print(f"  YAML ERROR: {yaml_err}")
elif yaml_data:
    print(f"OpenAPI: {yaml_data.get('openapi')} - {len(yaml_data.get('paths', {}))} paths")
if pm_err:
    print(f"  POSTMAN ERROR: {pm_err}")
elif pm_data:
    print(f"Postman: {len(pm_data.get('item', []))} requests")

if empty or py_errors or yaml_err or pm_err:
    sys.exit(1)
print("\nAll checks passed.")
