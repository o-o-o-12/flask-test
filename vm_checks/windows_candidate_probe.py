"""Run the sealed Windows journey against the candidate selected by the workflow."""

import json
import os
import re
import sys
import traceback

import windows_vm_probe as probe


candidate = os.environ["VM_SOURCE_SHA"]
if not re.fullmatch(r"[0-9a-f]{40}", candidate):
    raise RuntimeError("A complete candidate commit is required.")

# Only the source target changes. The sealed driver's behavior checks stay intact.
probe.REPORT["baseline_source_commit"] = probe.EXPECTED
probe.EXPECTED = candidate
probe.REPORT["source_commit"] = candidate
try:
    probe.main()
except Exception as error:
    probe.REPORT["fatal_error"] = {"type": type(error).__name__, "message": str(error)}
    traceback.print_exc()
finally:
    (probe.OUT / "vm-results.json").write_text(json.dumps(probe.REPORT, indent=2) + "\n", encoding="utf-8")
    summary = {key: value for key, value in probe.REPORT.items()
               if key not in {"source_hashes_before", "source_hashes_after", "home", "browser_results"}}
    print(json.dumps(summary, indent=2), flush=True)
sys.exit(0 if probe.REPORT["passed"] else 1)
