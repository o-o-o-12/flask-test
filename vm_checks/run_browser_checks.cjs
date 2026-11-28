"use strict";

// Keep the original failing browser contract unchanged; extend its real journey.
const fs = require("node:fs");
const path = require("node:path");
const { spawnSync } = require("node:child_process");
const original = spawnSync(process.execPath, [path.join(__dirname, "browser.cjs")], { stdio: "inherit" });
if (original.status !== 0) process.exit(original.status || 1);
const resultFile = path.join(process.env.VM_EVIDENCE_DIR, "browser-results.json");
const report = JSON.parse(fs.readFileSync(resultFile, "utf8"));
const extra = spawnSync(process.execPath, [path.join(__dirname, "resume_roundtrip.cjs")], { stdio: "inherit" });
report.additional_resume_roundtrip_passed = extra.status === 0;
report.passed = report.passed && report.additional_resume_roundtrip_passed;
fs.writeFileSync(resultFile, JSON.stringify(report, null, 2) + "\n");
process.exit(report.passed ? 0 : 1);
