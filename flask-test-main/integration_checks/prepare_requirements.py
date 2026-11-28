"""Extract the repository's exact Linux questionnaire pins without changing them."""

import argparse
from pathlib import Path
import re


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    raw = args.source.read_bytes()
    encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    lines = raw.decode(encoding).lstrip("\ufeff").splitlines()
    pins = []
    omitted = []
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([A-Za-z0-9_.-]+)==([A-Za-z0-9_.+!-]+)", line)
        if not match:
            raise SystemExit("Requirements must contain exact package==version pins.")
        if match[1].lower().replace("_", "-") in {"wmi", "pywin32"}:
            omitted.append(line)
        else:
            pins.append(line)
    names = {line.split("==", 1)[0].lower().replace("_", "-") for line in pins}
    if not {"flask", "mysql-connector-python"}.issubset(names):
        raise SystemExit("The application requirements must pin Flask and mysql-connector-python.")
    args.destination.parent.mkdir(parents=True, exist_ok=True)
    args.destination.write_text("\n".join(pins) + "\n", encoding="utf-8")
    print("Exact application pins selected for Linux questionnaire integration:")
    print("\n".join(pins))
    print("Excluded Windows-only packages (device scan behavior remains untested): " + ", ".join(omitted))


if __name__ == "__main__":
    main()
