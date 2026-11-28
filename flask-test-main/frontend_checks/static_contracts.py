#!/usr/bin/env python3
"""Static HTML contract checks; explicitly not a browser interaction test."""
import json
import argparse
import tempfile
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument("--rendered", type=Path, default=Path(tempfile.gettempdir()) / "safeguard-frontend-checks" / "rendered")
parser.add_argument("--out", type=Path, default=Path(tempfile.gettempdir()) / "safeguard-frontend-checks" / "results")
args = parser.parse_args()
RENDERED = args.rendered.resolve()


class Document(HTMLParser):
    def __init__(self, source):
        super().__init__(convert_charrefs=True)
        self.nodes = []
        self.feed(source)

    def handle_starttag(self, tag, attributes):
        self.nodes.append((tag, dict(attributes)))

    def matching(self, tag, **attrs):
        return [node for kind, node in self.nodes if kind == tag and all(node.get(key) == value for key, value in attrs.items())]


def read(name):
    return Document((RENDERED / "runtime" / (name + ".html")).read_text())


def main():
    results = []
    def record(name, assertion):
        assert assertion, name
        results.append({"name": name, "status": "pass", "method": "static parsed HTML; does not prove browser behavior"})

    manifest = json.loads((RENDERED / "manifest.json").read_text())
    for entry in manifest["templates"]:
        html = (RENDERED / entry["path"]).read_text()
        document = Document(html)
        ids = [attrs["id"] for _, attrs in document.nodes if "id" in attrs]
        record(entry["path"] + ": unique IDs", all(count == 1 for count in Counter(ids).values()))
        record(entry["path"] + ": one main landmark", len(document.matching("main")) == 1)
        record(entry["path"] + ": shared script once", len(document.matching("script", src="/static/js/script.js")) == 1)
        record(entry["path"] + ": no inline handlers", not any(key.startswith("on") for _, attrs in document.nodes for key in attrs))
    start = read("step1")
    record("Start and resume both use category_id expected by route", all(node.get("name") == "category_id" for node in start.matching("select")))
    record("Start and resume native selects required", all("required" in node for node in start.matching("select")))
    record("Start and resume are not disabled in source when choices exist", all("disabled" not in node for node in start.matching("button", type="submit")))
    empty = read("step1-empty")
    record("Empty start/resume disabled in source", all("disabled" in node for node in empty.matching("button", type="submit")))
    question = read("step3")
    radios = question.matching("input", type="radio")
    record("Question uses native radios with exact backend scoring", [node.get("value") for node in radios] == ["-2", "0", "1", "2"])
    record("Question radio name matches Rule_ID", {node.get("name") for node in radios} == {"102"})
    record("Question has required radio group", any("required" in node for node in radios))
    record("Back and Save bypass required answer", all("formnovalidate" in question.matching("button", value=action)[0] for action in ["back", "save"]))
    record("Saved answer selected using string-valued contract", "checked" in read("step3-saved").matching("input", type="radio", value="1")[0])
    scan = read("step2")
    record("Three explicit scan endpoints are preserved", {node.get("data-url") for node in scan.matching("button") if "data-scan-run" in node} == {"/firewallantivirus", "/update", "/access"})
    record("Preview body guard present", 'data-preview="true"' in (RENDERED / "preview" / "step2.html").read_text())
    report = read("step5")
    record("Print button available", sum("data-print-report" in node for node in report.matching("button")) == 1)
    output = args.out.resolve()
    output.mkdir(parents=True, exist_ok=True)
    (output / "static-contracts.json").write_text(json.dumps({"status": "passed", "checks": results, "count": len(results), "limitation": "Static parsed HTML only. No interaction, layout, coverage or transport claim is made by this static-only check."}, indent=2) + "\n")
    print(json.dumps({"static_checks_passed": len(results), "browser_checks_executed": 0}))


if __name__ == "__main__":
    main()
