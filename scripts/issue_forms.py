#!/usr/bin/env python3
"""The issue forms (.github/ISSUE_TEMPLATE/) and the labels they use (.github/labels.json).

    uv run --no-project --with pyyaml scripts/issue_forms.py check    # exit 1 if a form is invalid
    python3 scripts/issue_forms.py labels                             # create or update the labels (gh)

GitHub drops an invalid form without a word and ignores a label that doesn't exist, so CI checks
both. The same script is in placewise and placewise-data.
"""

import json
import subprocess
import sys
from pathlib import Path

GITHUB = Path(__file__).resolve().parent.parent / ".github"
FORMS = GITHUB / "ISSUE_TEMPLATE"
DEFAULT_LABELS = {"bug", "documentation", "enhancement", "question"}  # GitHub's own
INPUTS = {"input", "textarea", "dropdown", "checkboxes"}


def labels():
    return json.loads((GITHUB / "labels.json").read_text(encoding="utf-8"))


def problems(form, known):
    """What is wrong with one parsed form."""
    out = [f"no {k}" for k in ("name", "description", "body") if not form.get(k)]
    out += [f"unknown label {name!r}" for name in form.get("labels", []) if name not in known]
    seen = set()
    for i, part in enumerate(form.get("body") or []):
        kind, about = part.get("type"), part.get("attributes") or {}
        if kind == "markdown":
            out += [] if about.get("value") else [f"body[{i}]: empty markdown"]
            continue
        if kind not in INPUTS:
            out.append(f"body[{i}]: unknown type {kind!r}")
        if not about.get("label"):
            out.append(f"body[{i}]: no label")
        if not part.get("id") or part["id"] in seen:
            out.append(f"body[{i}]: no id, or one used twice")
        seen.add(part.get("id"))
        if kind in ("dropdown", "checkboxes") and not about.get("options"):
            out.append(f"body[{i}]: no options")
    if not any((p.get("validations") or {}).get("required") for p in form.get("body") or []):
        out.append("nothing is required")
    return out


def check():
    import yaml

    known = DEFAULT_LABELS | {x["name"] for x in labels()}
    found = []
    forms = sorted(p for p in FORMS.glob("*.yml") if p.name != "config.yml")
    for path in forms:
        form = yaml.safe_load(path.read_text(encoding="utf-8"))
        found += [f"{path.name}: {x}" for x in problems(form, known)]
    config = yaml.safe_load((FORMS / "config.yml").read_text(encoding="utf-8"))
    if config.get("blank_issues_enabled") is not False:
        found.append("config.yml: blank issues are on")
    for link in config.get("contact_links", []):
        found += [f"config.yml: a link without {k}" for k in ("name", "url", "about") if not link.get(k)]
    print("\n".join(found) or f"{len(forms)} issue forms: ok")
    return bool(found) or not forms


def sync():
    for x in labels():
        args = ["--color", x["color"], "--description", x["description"], "--force"]
        subprocess.run(["gh", "label", "create", x["name"], *args], check=True, cwd=GITHUB.parent)
    return 0


if __name__ == "__main__":
    commands = {"check": check, "labels": sync}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        sys.exit(__doc__)
    sys.exit(commands[sys.argv[1]]())
