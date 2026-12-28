"""Show the steps and failing logs of a Harness run: python -m rollout.steps <run id> ..."""

import json
import re
import sys

import requests

from rollout.harness import BASE, Harness


def steps(harness, run_id):
    data = harness.call(
        "GET",
        f"/pipeline/api/pipelines/execution/v2/{run_id}",
        params={"renderFullBottomGraph": "true"},
    )
    nodes = (data.get("executionGraph") or {}).get("nodeMap", {}).values()
    found = []
    for node in sorted(nodes, key=lambda n: n.get("startTs") or 0):
        keys = [
            k
            for r in node.get("executableResponses") or []
            for body in r.values()
            if isinstance(body, dict)
            for k in body.get("logKeys") or []
        ]
        found.append(
            {
                "name": node["name"],
                "type": node["stepType"],
                "status": node["status"],
                "error": (node.get("failureInfo") or {}).get("message"),
                "log_keys": keys or [node.get("logBaseKey")],
            }
        )
    return found


def log(harness, key):
    reply = requests.get(
        BASE + "/gateway/log-service/blob",
        params={"accountID": harness.account, "key": key},
        headers={"x-api-key": harness.key},
        timeout=60,
    )
    if not reply.ok:
        return f"log not available: {reply.status_code}"
    lines = [json.loads(x) for x in reply.text.splitlines() if x.startswith("{")]
    return "".join(x.get("out", "").rstrip("\n") + "\n" for x in lines)


def tests_run(harness, run_id):
    """Add up the test counts the test steps printed."""
    total = 0
    for step in steps(harness, run_id):
        if step["type"] != "Run":
            continue
        for key in filter(None, step["log_keys"]):
            total += count_tests(log(harness, key))
    return total


def count_tests(text):
    text = re.sub(r"\x1b\[[0-9;]*m", "", text)
    pytest = re.findall(r"(?:^|\s)(\d+) passed.* in [\d.]+s", text)
    unittest = re.findall(r"^Ran (\d+) tests? in", text, re.MULTILINE)
    node = re.findall(r"^\S+ pass (\d+)$", text, re.MULTILINE)
    vitest = re.findall(r"^\s*Tests\s+(\d+) passed", text, re.MULTILINE)
    return sum(int(n) for n in pytest + unittest + node + vitest)


def main(run_ids):
    harness = Harness()
    for run_id in run_ids:
        for step in steps(harness, run_id):
            print(step["status"], step["type"], step["name"], step["error"] or "")
            # An Action step's log ends with its environment, so only a failure prints.
            quiet = step["type"] == "Action" and step["status"] != "Failed"
            if step["type"] not in ("Run", "Action") or quiet:
                continue
            if step["name"] == "clone repo":
                continue
            # The end of the log is enough to read an error or a test count.
            size = 2500 if step["status"] == "Failed" else 300
            for key in step["log_keys"]:
                text = log(harness, key) if key else "no log key"
                print(text.replace(harness.account, "<account>")[-size:])


if __name__ == "__main__":
    main(sys.argv[1:])
