"""Put pipelines on Harness and run them.

python -m rollout.move <project> ...   the converter's pipelines
python -m rollout.move --approved      the wave in waves/next, with its repairs
"""

import json
import pathlib
import re
import sys
import time

import yaml

from rollout.harness import Harness, HarnessError
from rollout.steps import tests_run

ROOT = pathlib.Path(__file__).resolve().parent.parent
OWNER = "https://github.com/pg2342-hub"
# On a new account the GitHub Action step runs actions built for node16 and older.
# Node20 needs the CI_GHA_USE_NEKTOS_V2 flag, which Harness Support turns on.
# Until then, use the last releases that still run on node16.
NODE16 = {"actions/setup-python@v5": "actions/setup-python@v4"}
# When a stage sets up two languages, Harness kept only the first one on PATH
# (seen on clinic-voice-agent, where Python fell back to the machine's 3.10).
# Each later one is put on PATH by hand, from the folder the setup action uses.
TOOLS = {"setup-python": ("Python", "python"), "setup-node": ("node", "node")}
DONE = {"Success", "Failed", "Errored", "Aborted", "Expired", "IgnoreFailed"}


def adapt(project, converted_text, scope, fix_actions=True):
    """Name the pipeline and clone the public repo with plain git.

    The converter expects a GitHub connector. These repos are public, so the
    pipeline clones them itself and Harness gets no access to the account.
    """
    data = yaml.safe_load(converted_text)
    pipeline = data["pipeline"]
    pipeline["identifier"] = re.sub(r"\W", "_", project)
    pipeline["name"] = project
    pipeline["orgIdentifier"] = scope["orgIdentifier"]
    pipeline["projectIdentifier"] = scope["projectIdentifier"]
    pipeline.pop("properties", None)
    for item in pipeline["stages"]:
        for part in item.get("parallel", [item]):
            spec = part["stage"]["spec"]
            spec["cloneCodebase"] = False
            clone = {
                "identifier": "clone_repo",
                "name": "clone repo",
                "type": "Run",
                "spec": {
                    "shell": "Bash",
                    "command": f"git clone -q --depth 1 {OWNER}/{project}.git .",
                },
            }
            for entry in spec["execution"]["steps"]:
                step = entry.get("step", {})
                if step.get("type") == "Action" and fix_actions:
                    uses = step["spec"]["uses"]
                    step["spec"]["uses"] = NODE16.get(uses, uses)
            if fix_actions:
                second_setups(spec["execution"]["steps"])
            spec["execution"]["steps"].insert(0, {"step": clone})
    return yaml.safe_dump(data, sort_keys=False)


def second_setups(steps):
    """Put the second and later languages of a stage on PATH, step by step."""
    seen, prefix = 0, ""
    for entry in steps:
        step = entry.get("step", {})
        if step.get("type") == "Action":
            tool = re.match(r"actions/(setup-\w+)@", step["spec"]["uses"])
            if not tool or tool[1] not in TOOLS:
                continue
            seen += 1
            if seen > 1:
                folder, option = TOOLS[tool[1]]
                version = str(step["spec"]["with"][f"{option}-version"])
                found = f"/opt/hostedtoolcache/{folder}/{version}*/x64/bin"
                prefix += f'export PATH="$(ls -d {found} | tail -1):$PATH"\n'
        elif step.get("type") == "Run" and prefix:
            step["spec"]["command"] = prefix + step["spec"]["command"]


def summary(project, run_id, run, fix_actions):
    start, end = run.get("startTs"), run.get("endTs")
    return {
        "project": project,
        "as_converted": not fix_actions,
        "run": run_id,
        "status": run["status"],
        "seconds": round((end - start) / 1000) if start and end else None,
        "error": (run.get("executionErrorInfo") or {}).get("message")
        or (run.get("failureInfo") or {}).get("message"),
    }


def pipeline_text(project):
    """The repaired pipeline when the approved wave has one, else the converter's."""
    repaired = ROOT / f"waves/next/pipelines/{project}.yml"
    if repaired.exists():
        return repaired.read_text()
    return (ROOT / f"data/converted/{project}.yml").read_text()


def main(projects):
    if projects == ["--approved"]:
        projects = json.loads((ROOT / "waves/next/wave.json").read_text())["projects"]
    fix_actions = "--as-converted" not in projects
    projects = [p for p in projects if not p.startswith("--")]
    harness = Harness()
    results, waiting = [], {}
    for project in projects:
        text = adapt(project, pipeline_text(project), harness.scope, fix_actions)
        name = re.sub(r"\W", "_", project)
        try:
            harness.save_pipeline(name, text)
            waiting[project] = harness.start(name)
        except HarnessError as error:
            results.append(
                {"project": project, "status": "Refused", "error": str(error)}
            )
    deadline = time.time() + 1380
    while waiting and time.time() < deadline:
        time.sleep(5)
        for project, run_id in list(waiting.items()):
            run = harness.execution(run_id)
            if run["status"] in DONE:
                row = summary(project, run_id, run, fix_actions)
                row["tests"] = tests_run(harness, run_id)
                results.append(row)
                del waiting[project]
    results += [
        {"project": p, "run": r, "status": "Still running", "error": None}
        for p, r in waiting.items()
    ]
    print(json.dumps(results, indent=1))
    out = ROOT / "data/runs.json"
    known = json.loads(out.read_text()) if out.exists() else []
    out.write_text(json.dumps(known + results, indent=1) + "\n")
    return 0 if all(r["status"] == "Success" for r in results) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
