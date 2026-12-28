"""Read what is on the Harness account right now: python -m rollout.account

Live means the last run on Harness passed. Used means at least one passing run
was started by something other than this rollout, such as a schedule or a person.
"""

import json
import pathlib

from rollout.harness import Harness

ROOT = pathlib.Path(__file__).resolve().parent.parent
# Runs started through the API by rollout.move carry this trigger type.
ROLLOUT_TRIGGER = "MANUAL"


def executions(harness):
    page, found = 0, []
    while True:
        data = harness.call(
            "POST",
            "/pipeline/api/pipelines/execution/summary",
            body=json.dumps({"filterType": "PipelineExecution"}),
            params={"page": page, "size": 50},
            content_type="application/json",
        )
        for run in data["content"]:
            found.append(
                {
                    "project": run["name"],
                    "run": run["planExecutionId"],
                    "status": run["status"],
                    "trigger": run["executionTriggerInfo"]["triggerType"],
                    "started": run["startTs"],
                    "seconds": round((run["endTs"] - run["startTs"]) / 1000)
                    if run.get("endTs")
                    else None,
                }
            )
        page += 1
        if page >= data["totalPages"]:
            return found


def summarise(runs):
    projects = {}
    for run in sorted(runs, key=lambda r: r["started"]):
        row = projects.setdefault(
            run["project"], {"runs": 0, "failed": 0, "used": False}
        )
        row["runs"] += 1
        row["failed"] += run["status"] == "Failed"
        row["live"] = run["status"] == "Success"
        row["last_run"] = run["run"]
        row["used"] |= run["status"] == "Success" and run["trigger"] != ROLLOUT_TRIGGER
    return dict(sorted(projects.items()))


def main():
    runs = executions(Harness())
    projects = summarise(runs)
    data = {"projects": projects, "runs": runs}
    (ROOT / "data/account.json").write_text(json.dumps(data, indent=1) + "\n")
    live = sum(p["live"] for p in projects.values())
    used = sum(p["used"] for p in projects.values())
    print(f"{len(projects)} on Harness, {live} live, {used} used, {len(runs)} runs")
    print(json.dumps(runs, separators=(",", ":")))


if __name__ == "__main__":
    main()
