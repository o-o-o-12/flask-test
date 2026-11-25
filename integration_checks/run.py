"""Run the integration suite and retain honest machine-readable results."""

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
        "database": "disposable MySQL service, test-only schema; production model not validated",
        "windows_device_scans": "not executed; unused winreg import shim on Linux",
        "packages": {},
    }
    try:
        for name in ("Flask", "Werkzeug", "Jinja2", "MarkupSafe", "mysql-connector-python"):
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
