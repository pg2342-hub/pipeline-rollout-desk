"""Build docs/index.html from the files in data/: python scripts/build_demo.py"""

import collections
import html
import json
import pathlib

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO = "pipeline-rollout-desk"
CODE = f"https://github.com/pg2342-hub/{REPO}"
LOSS = {
    "step condition": "a rule about when a step runs",
    "unresolved GitHub expression": "a GitHub expression left in the file",
    "GitHub-only output file": "output written to a file only GitHub has",
    "always runs": "a step that must always run",
    "runs only on failure": "a step that must run only after a failure",
    "job condition": "a rule about when a job runs",
    "job order": "the order of the jobs",
    "step folder": "the folder a step runs in",
    "continue on error": "permission for a step to fail",
    "converter error": "everything, because the converter stopped with an error",
}
esc = html.escape


def load(name):
    return json.loads((ROOT / "data" / name).read_text())


def two_languages(project):
    """Whether one job sets up more than one language, from the converted file."""
    path = ROOT / f"data/converted/{project}.yml"
    if not path.exists():
        return False
    for item in yaml.safe_load(path.read_text())["pipeline"]["stages"]:
        for part in item.get("parallel", [item]):
            steps = part["stage"]["spec"].get("execution", {}).get("steps", [])
            uses = [s.get("step", {}).get("spec", {}).get("uses", "") for s in steps]
            if sum(u.startswith("actions/setup-") for u in uses) > 1:
                return True
    return False


def states(plan, runs, proposal):
    """What each project looked like at each point of the rollout."""
    first = {r["project"]: r for r in runs if r["as_converted"]}
    fixed = {r["project"]: r for r in runs if not r["as_converted"]}
    second = set(proposal["wave"]["projects"])
    # The newest run counts, so a project that was fixed after a failure shows as live.
    result = {}
    for row in plan:
        name = row["project"]
        if row["wave"] == "held":
            waiting = "held"
        elif row["losses"]:
            waiting = "damaged"
        else:
            waiting = "clean"
        before = "failed" if name in first else waiting
        latest = waiting
        if name in fixed:
            latest = "live" if fixed[name]["status"] == "Success" else "failed"
        after = latest if name in first else "ready" if name in second else waiting
        result[name] = {
            "before": before,
            "after": after,
            "latest": latest,
            "group": 1 if name in first else 2 if name in second else 3,
            "losses": sorted({LOSS[x["kind"]] for x in row["losses"]}),
            "tests": fixed.get(name, {}).get("tests"),
        }
    return result


def grid(rows):
    groups = [
        (1, "Wave 1", "small ones first"),
        (2, "Wave 2", "picked and prepared by the agent"),
        (3, "Later", "still to plan, or held because they use secrets"),
    ]
    out = []
    for key, title, note in groups:
        names = [n for n, r in rows.items() if r["group"] == key]
        cells = "".join(
            f'<button type="button" class="sq" data-p="{esc(n)}" aria-label="{esc(n)}">'
            f"</button>"
            for n in names
        )
        out.append(
            f'<div class="grp"><h3>{title} <span>{len(names)} projects, {note}</span></h3>'
            f'<div class="sqs">{cells}</div></div>'
        )
    return "".join(out)


def funnel(steps):
    top = steps[0][1]
    row, left, width = 46, 250, 520
    out = [
        (
            f'<svg viewBox="0 0 860 {row * len(steps) + 8}" role="img" '
            f'aria-label="{esc(", ".join(f"{n}: {v}" for n, v, _ in steps))}">'
        )
    ]
    for i, (name, value, note) in enumerate(steps):
        y = i * row + 6
        bar = value / top * width
        fill = "var(--green)" if name == "Live" else "var(--ink)"
        out.append(f'<text x="0" y="{y + 15}" class="fl">{esc(name)}</text>')
        out.append(f'<text x="0" y="{y + 32}" class="fn">{esc(note)}</text>')
        if value:
            out.append(
                f'<rect x="{left}" y="{y}" width="{bar:.1f}" height="30" rx="4" fill="{fill}"/>'
            )
        else:
            out.append(
                f'<line x1="{left}" x2="{left}" y1="{y}" y2="{y + 30}" '
                f'stroke="var(--ink)" stroke-width="2"/>'
            )
        out.append(
            f'<text x="{left + bar + 12:.1f}" y="{y + 23}" class="fv">{value}</text>'
        )
    return "".join(out) + "</svg>"


def update_card(proposal):
    u = proposal["update"]
    changed = "".join(f"<li>{esc(x)}</li>" for x in u["what_changed"])
    risks = "".join(
        f"<li><b>{esc(r['risk'])}</b> {esc(r['cause'])} "
        f"<span>Cites {len(r['runs'])} runs.</span></li>"
        for r in u["risks"]
    )
    actions = "".join(
        f"<tr><td>{esc(a['who'])}</td><td>{esc(a['action'])}</td><td>{esc(a['by'])}</td></tr>"
        for a in u["next_actions"]
    )
    return (
        f'<article class="upd"><p class="hl">{esc(u["headline"])}</p>'
        f"<h3>What changed</h3><ul>{changed}</ul><h3>At risk</h3><ul>{risks}</ul>"
        f'<h3>Who acts next</h3><div class="scroll"><table class="t"><thead><tr><th>Who</th>'
        f"<th>Action</th><th>When</th></tr></thead><tbody>{actions}</tbody></table></div></article>"
    )


def main():
    plan, runs, proposal = load("plan.json"), load("runs.json"), load("proposal.json")
    rows = states(plan, runs, proposal)
    expected = load("expected_tests.json")
    fixed = {r["project"]: r for r in runs if not r["as_converted"]}.values()
    raw = [r for r in runs if r["as_converted"]]
    live = [r for r in fixed if r["status"] == "Success"]
    tests = sum(r["tests"] for r in live)
    if any(r["tests"] != expected[r["project"]] for r in live):
        raise SystemExit("a live project ran a different number of tests than expected")
    first_tries = {}
    for r in runs:
        if not r["as_converted"] and r["project"] in proposal["wave"]["projects"]:
            first_tries.setdefault(r["project"], r)
    first_tries = first_tries.values()
    two_later = sum(
        two_languages(r["project"]) and r["project"] not in {x["project"] for x in runs}
        for r in plan
    )
    errors = sum(any(x["kind"] == "converter error" for x in r["losses"]) for r in plan)
    lost = sum(bool(r["losses"]) for r in plan) - errors
    repaired = sum(
        bool(r["losses"]) for r in plan if r["project"] in proposal["wave"]["projects"]
    )
    kinds = collections.Counter(
        k for r in plan for k in {x["kind"] for x in r["losses"]}
    )
    steps = [
        ("Projects", len(plan), "with a GitHub workflow"),
        ("Converted", len(plan) - errors, "by the open-source converter"),
        ("Run on Harness", len(fixed), "in two approved waves"),
        ("Live", len(live), "last run on Harness passed"),
        ("Used", proposal["update"]["used"], "started by a push or a schedule"),
    ]
    page = (ROOT / "scripts/template.html").read_text()
    values = {
        "LIVE": len(live),
        "RAW": len(raw),
        "RAW_PASSED": sum(r["status"] == "Success" for r in raw),
        "TESTS": tests,
        "TOTAL": len(plan),
        "LOST": lost,
        "ERRORS": errors,
        "CLEAN": len(plan) - lost - errors,
        "CONDITION": kinds["step condition"],
        "REPAIRED": repaired,
        "WAVE2": len(proposal["wave"]["projects"]),
        "USED": proposal["update"]["used"],
        "COST": f"{proposal['cost']:.2f}",
        "CALLS": proposal["calls"],
        "READS": proposal["harness_reads"],
        "FILES": proposal["files_read"],
        "WAVE1_TESTS": sum(expected[r["project"]] for r in raw),
        "WAVE2_FIRST": sum(r["status"] == "Success" for r in first_tries),
        "TWO_LATER": two_later,
        "GRID": grid(rows),
        "FUNNEL": funnel(steps),
        "UPDATE": update_card(proposal),
        "REASON": esc(proposal["wave"]["reason"]),
        "CODE": CODE,
        "DATA": json.dumps(rows, separators=(",", ":")).replace("</", "<\\/"),
    }
    for key, value in values.items():
        page = page.replace("{{" + key + "}}", str(value))
    if "{{" in page:
        raise SystemExit("a placeholder was not filled")
    out = ROOT / "docs/index.html"
    out.write_text(page)
    print(
        "wrote",
        out.relative_to(ROOT),
        {k: v for k, v in values.items() if len(str(v)) < 8},
    )


if __name__ == "__main__":
    main()
