"""Sort workflows into waves: python -m rollout.plan"""

import collections
import json
import pathlib

import yaml

from rollout.check import losses, uses_secrets

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIRST_WAVE = 10


def size(text):
    jobs = yaml.safe_load(text)["jobs"].values()
    return sum(
        len(j.get("steps", [])) * max(1, len(j.get("strategy", {}).get("matrix", {})))
        for j in jobs
    )


def build(root=ROOT):
    rows = []
    for path in sorted((root / "data/workflows").glob("*.yml")):
        text = path.read_text()
        converted = root / "data/converted" / path.name
        found = losses(text, converted.read_text() if converted.exists() else "")
        rows.append(
            {
                "project": path.stem,
                "steps": size(text),
                "secrets": uses_secrets(text),
                "losses": found,
            }
        )
    clean = sorted(
        (r for r in rows if not r["losses"] and not r["secrets"]),
        key=lambda r: (r["steps"], r["project"]),
    )
    first = {r["project"] for r in clean[:FIRST_WAVE]}
    for r in rows:
        if r["secrets"]:
            r["wave"] = "held"
        elif r["losses"]:
            r["wave"] = "3 fix first"
        else:
            r["wave"] = "1 first" if r["project"] in first else "2 clean"
    return rows


def main():
    rows = build()
    (ROOT / "data/plan.json").write_text(json.dumps(rows, indent=1) + "\n")
    print(dict(sorted(collections.Counter(r["wave"] for r in rows).items())))
    kinds = collections.Counter(
        k for r in rows for k in {x["kind"] for x in r["losses"]}
    )
    print(dict(kinds.most_common()))
    print("wave 1:", ", ".join(r["project"] for r in rows if r["wave"] == "1 first"))


if __name__ == "__main__":
    main()
