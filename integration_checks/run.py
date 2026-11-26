"""Run the integration suite and retain honest machine-readable results."""

import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import sys
import time
import unittest


def main():
    destination = Path(os.environ.get("INTEGRATION_REPORT", "integration-results.json"))
    started = time.monotonic()
    evidence = {
        "python": platform.python_version(),
        "github_commit": os.environ.get("GITHUB_SHA"),
        "database": "disposable MySQL service, test-only schema; production model not validated",
        "windows_device_scans": "not executed; unused winreg import shim on Linux",
        "packages": {},
    }
    root = Path(__file__).resolve().parents[1]
    inputs = [
        root / "flask-test" / "app.py",
        *sorted((root / "flask-test" / "routes").glob("*.py")),
        Path(__file__).parent / "schema.sql",
        Path(__file__).parent / "test_workflow.py",
        Path(__file__).resolve(),
    ]
    evidence["input_sha256"] = {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in inputs
    }
    try:
        for name in ("Flask", "Werkzeug", "Jinja2", "MarkupSafe", "blinker", "mysql-connector-python"):
            evidence["packages"][name] = importlib.metadata.version(name)
        import test_workflow
        suite = unittest.defaultTestLoader.loadTestsFromModule(test_workflow)
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        evidence.update(test_workflow.METRICS)
        evidence.update({
            "tests_run": result.testsRun,
            "failures": len(result.failures),
            "errors": len(result.errors),
            "skipped": len(result.skipped),
            "passed": result.wasSuccessful() and result.testsRun > 0 and not result.skipped,
        })
    except Exception as exc:
        evidence.update({"passed": False, "startup_error_type": type(exc).__name__})
        raise
    finally:
        evidence["elapsed_seconds"] = round(time.monotonic() - started, 3)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    return 0 if evidence["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
