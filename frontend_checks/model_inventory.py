#!/usr/bin/env python3
"""Read Workbench model XML; emit only table and column names, never data or credentials."""
import argparse
import json
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
parser.add_argument("--out", type=Path, required=True)
args = parser.parse_args()
models = []
for model in sorted(args.root.rglob("*.mwb")):
    if "node_modules" in model.parts:
        continue
    entry = {"model": model.name, "tables": []}
    try:
        with zipfile.ZipFile(model) as archive:
            documents = [info for info in archive.infolist() if info.filename.endswith(".xml") and info.file_size <= 20_000_000]
            for info in documents:
                tree = ET.fromstring(archive.read(info))
                for table in tree.iter():
                    if table.attrib.get("struct-name") != "db.mysql.Table":
                        continue
                    name = next((node.text for node in table if node.attrib.get("key") == "name"), None)
                    columns = []
                    for column in table.iter():
                        if column.attrib.get("struct-name") == "db.mysql.Column":
                            columns.append(next((node.text for node in column if node.attrib.get("key") == "name"), None))
                    entry["tables"].append({"name": name, "columns": columns})
        entry["status"] = "read" if entry["tables"] else "no-table-names-found"
    except (OSError, zipfile.BadZipFile, ET.ParseError, RuntimeError):
        entry["status"] = "unavailable-or-unrecognized"
    models.append(entry)
args.out.mkdir(parents=True, exist_ok=True)
report = {"scope": "Informational model names only; not a database connection or schema migration", "models": models}
(args.out / "model-inventory.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report))
