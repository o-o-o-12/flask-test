#!/usr/bin/env python3
"""Compile every application Python source in memory, without importing it."""
import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--app", type=Path, default=Path(__file__).resolve().parent.parent / "flask-test")
parser.add_argument("--out", type=Path, default=Path(tempfile.gettempdir()) / "safeguard-frontend-checks" / "results")
args = parser.parse_args()
args.out.mkdir(parents=True, exist_ok=True)
required = ["app.py", *[f"routes/step{step}.py" for step in range(1, 6)]]
missing = [name for name in required if not (args.app / name).is_file()]
results = []
for source in sorted(args.app.rglob("*.py")):
    if "__pycache__" in source.parts:
        continue
    data = source.read_bytes()
    entry = {"file": str(source.relative_to(args.app)), "sha256": hashlib.sha256(data).hexdigest()}
    try:
        compile(data, entry["file"], "exec", dont_inherit=True)
        entry["status"] = "pass"
    except (SyntaxError, ValueError) as error:
        entry.update(status="fail", error=f"{type(error).__name__}: {error.msg if isinstance(error, SyntaxError) else str(error)}", line=getattr(error, "lineno", None))
    results.append(entry)
report = {"scope": "All application .py sources; in-memory compilation only, no imports or execution", "files": results, "missing_required_files": missing, "passed": not missing and bool(results) and all(item["status"] == "pass" for item in results)}
(args.out / "python-compile.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps({"python_sources": len(results), "missing_required_files": missing, "passed": report["passed"]}))
sys.exit(0 if report["passed"] else 1)
