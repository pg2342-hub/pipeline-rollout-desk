"""Put converted pipelines on Harness and run them: python -m rollout.move <project> ..."""

import json
import pathlib
import re
import sys
import time

import yaml

from rollout.harness import Harness, HarnessError

ROOT = pathlib.Path(__file__).resolve().parent.parent
OWNER = "https://github.com/pg2342-hub"
DONE = {"Success", "Failed", "Errored", "Aborted", "Expired", "IgnoreFailed"}


def adapt(project, converted_text, scope):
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
                    "command": f"git clone --depth 1 {OWNER}/{project}.git .",
                },
            }
            spec["execution"]["steps"].insert(0, {"step": clone})
    return yaml.safe_dump(data, sort_keys=False)


def summary(project, run_id, run):
    start, end = run.get("startTs"), run.get("endTs")
    return {
        "project": project,
        "run": run_id,
        "status": run["status"],
        "seconds": round((end - start) / 1000) if start and end else None,
        "error": (run.get("executionErrorInfo") or {}).get("message")
        or (run.get("failureInfo") or {}).get("message"),
    }


def main(projects):
    harness = Harness()
    results, waiting = [], {}
    for project in projects:
        converted = (ROOT / f"data/converted/{project}.yml").read_text()
        text = adapt(project, converted, harness.scope)
        name = re.sub(r"\W", "_", project)
        try:
            harness.save_pipeline(name, text)
            waiting[project] = harness.start(name)
        except HarnessError as error:
            results.append(
                {"project": project, "status": "Refused", "error": str(error)}
            )
    deadline = time.time() + 1200
    while waiting and time.time() < deadline:
        time.sleep(5)
        for project, run_id in list(waiting.items()):
            run = harness.execution(run_id)
            if run["status"] in DONE:
                results.append(summary(project, run_id, run))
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
