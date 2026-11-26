#!/usr/bin/env python3
"""Render frontend-only fixtures. Never import or start the Flask application."""
import argparse
import hashlib
import json
import shutil
import tempfile
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

ROOT = Path(__file__).resolve().parent
DEFAULT_APP = ROOT.parent / "flask-test"
ENDPOINTS = {
    "step1.selector": "/",
    "step1.submit": "/submit",
    "second": "/scan",
    "step2.double_scan": "/firewallantivirus",
    "step2.update": "/update",
    "step2.access": "/access",
    "step3.start": "/start",
    "step3.survey_section": "/section/{step}",
    "step3.save": "/save",
    "step3.submit_assess": "/submit",
    "step4.show_results": "/results",
    "step4.notmet_results": "/notmet",
    "step4.partly_results": "/partly",
    "step5.report": "/report",
}


def url_for(endpoint, **values):
    if endpoint == "static":
        return "/static/" + values["filename"]
    if endpoint not in ENDPOINTS:
        raise ValueError(f"Unknown route contract: {endpoint}")
    return ENDPOINTS[endpoint].format(**values)


RULES = [
    {"Rule_ID": 101, "Description": "Do you require multi-factor authentication for important accounts?", "Importance": "A second sign-in check helps protect an account when a password is stolen."},
    {"Rule_ID": 102, "Description": "Do you keep software and operating systems up to date?", "Importance": "Updates fix known weaknesses that could put your information at risk."},
    {"Rule_ID": 103, "Description": "Do you test that your backups can be restored?", "Importance": "A tested recovery process helps you get back to work after an incident."},
    {"Rule_ID": 104, "Description": "Do you limit administrator access to people who need it?", "Importance": "Limiting access reduces the impact of mistakes and compromised accounts."},
]
SCORING = [{"value": -2, "label": "No"}, {"value": 0, "label": "Not sure"}, {"value": 1, "label": "Partly"}, {"value": 2, "label": "Yes"}]
REMEDIATIONS = [
    "Turn on multi-factor authentication for email, administrator, and business accounts.",
    "Enable automatic updates and review devices that need a restart.",
    "Restore a sample file from your backup and record the result.",
    "Review administrator accounts and remove access that is no longer needed.",
]


def question(step=1, saved=None):
    return dict(current_step=3, rule=RULES[step], step=step, total_steps=len(RULES), options=SCORING,
                saved_answers={} if saved is None else saved,
                desc=[item["Description"] for item in RULES], reason=[item["Importance"] for item in RULES])


def report3_fixture():
    """Independent sample matching the supplied Report 3 manual questionnaire."""
    sample = json.loads((ROOT / "report3_fixture.json").read_text())
    questions = sample["questions"]
    not_met = [[item, item["Recommendation"]] for item in questions if item["answer_value"] == -2]
    partly = [[item, item["Recommendation"]] for item in questions if item["answer_value"] in (0, 1)]
    met = [item for item in questions if item["answer_value"] == 2]
    return dict(current_step=5, standard=sample["standard"], not_met=len(not_met), partly=len(partly),
                met=len(met), unchecked=0, nmdesc=not_met, pdesc=partly, mdesc=met, udesc=[])


def fixtures():
    results = dict(current_step=4, score=1, max_score=6, r_id=[r["Rule_ID"] for r in RULES],
                   answers=["-2", "1", "2", "null"], not_met=1, partly=1, met=1, unchecked=1, total=4,
                   nmdesc=[RULES[0], REMEDIATIONS[0]], pdesc=[RULES[1], REMEDIATIONS[1]],
                   udesc=[RULES[3], REMEDIATIONS[3]])
    empty_results = dict(current_step=4, score=0, max_score=0, r_id=[], answers=[], not_met=0, partly=0,
                         met=0, unchecked=0, total=0, nmdesc=[], pdesc=[], udesc=[])
    report = dict(current_step=5, standard="Cyber Essentials · Sample", not_met=1, partly=1, met=1, unchecked=1,
                  nmdesc=[[RULES[0], REMEDIATIONS[0]]], pdesc=[[RULES[1], REMEDIATIONS[1]]],
                  mdesc=[RULES[2]], udesc=[RULES[3]])
    empty_report = dict(current_step=5, standard="Sample standard", not_met=0, partly=0, met=0, unchecked=0,
                        nmdesc=[], pdesc=[], mdesc=[], udesc=[])
    return {
        "base": ("base.html", dict(current_step=1)),
        "step1": ("step1.html", dict(current_step=1, options=[{"name": "Cyber Essentials"}, {"name": "Small Business Security"}], saves=[1042, 1087])),
        "step1-empty": ("step1.html", dict(current_step=1, options=[], saves=[])),
        "step1-escaped": ("step1.html", dict(current_step=1, options=[{"name": '<img src=x onerror="window.fixtureInjection=true">'}], saves=["<script>unsafe</script>"])),
        "step2": ("step2.html", dict(current_step=2)),
        "step3": ("step3.html", question()),
        "step3-saved": ("step3.html", question(saved={"102": "1"})),
        "step3-first": ("step3.html", question(step=0)),
        "step3-last": ("step3.html", question(step=3)),
        "step4": ("step4.html", results),
        "step4-empty": ("step4.html", empty_results),
        "step5": ("step5.html", report),
        "step5-empty": ("step5.html", empty_report),
        "step5-report3": ("step5.html", report3_fixture()),
        "notmet": ("notmet.html", dict(current_step=4, standard="Cyber Essentials · Sample", nmdesc=report["nmdesc"])),
        "notmet-empty": ("notmet.html", dict(current_step=4, standard="Sample standard", nmdesc=[])),
        "partly": ("partly.html", dict(current_step=4, standard="Cyber Essentials · Sample", pdesc=report["pdesc"])),
        "partly-empty": ("partly.html", dict(current_step=4, standard="Sample standard", pdesc=[])),
        "exit": ("exit.html", {}),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--app", type=Path, default=DEFAULT_APP)
    parser.add_argument("--out", type=Path, default=Path(tempfile.gettempdir()) / "safeguard-frontend-checks" / "rendered")
    args = parser.parse_args()
    env = Environment(loader=FileSystemLoader(args.app / "templates"), undefined=StrictUndefined, autoescape=select_autoescape(["html"]))
    env.globals.update(url_for=url_for, get_flashed_messages=lambda **kwargs: [])
    output = args.out
    output.mkdir(parents=True, exist_ok=True)
    shutil.copytree(args.app / "static", output / "static", dirs_exist_ok=True)
    manifest = {"mode": "offline frontend fixture; no Flask imports or real transport", "templates": [], "sources": {}, "endpoint_map": ENDPOINTS,
                "fixture_data": {"report3_fixture.json": hashlib.sha256((ROOT / "report3_fixture.json").read_bytes()).hexdigest()}}
    for path in sorted((args.app / "templates").glob("*.html")):
        env.parse(path.read_text())
        manifest["sources"][str(path.relative_to(args.app))] = hashlib.sha256(path.read_bytes()).hexdigest()
    for path in sorted((args.app / "static").rglob("*")):
        if path.is_file():
            manifest["sources"][str(path.relative_to(args.app))] = hashlib.sha256(path.read_bytes()).hexdigest()
    for name, (template, context) in fixtures().items():
        for mode, preview in [("runtime", False), ("preview", True)]:
            page = env.get_template(template).render(**context, preview=preview)
            page = page.replace("<title>", "<title>OFFLINE SAMPLE — ", 1)
            if preview:
                banner = '<div data-offline-fixture-label style="padding:10px 16px;background:#243c32;color:#e7fff1;font:600 12px/1.4 system-ui;letter-spacing:.08em;text-align:center">OFFLINE PREVIEW · SAMPLE DATA · NO BACKEND CONNECTED</div>'
                body_pos = page.index(">", page.index("<body")) + 1
                page = page[:body_pos] + banner + page[body_pos:]
            target = output / mode / f"{name}.html"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(page)
            manifest["templates"].append({"fixture": name, "template": template, "mode": mode, "path": str(target.relative_to(output)), "sha256": hashlib.sha256(page.encode()).hexdigest(), "context_keys": sorted(context)})
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps({"status": "rendered", "distinct_templates": len(set(item["template"] for item in manifest["templates"])), "fixture_pages": len(manifest["templates"]), "output": str(output)}))


if __name__ == "__main__":
    main()
