"""Compare a GitHub Actions workflow with the pipeline a converter wrote for it.

Lists behaviour that did not survive the conversion. It reads files only, so a
workflow with no findings still has to run before it counts as moved.
"""

import re

import yaml

GITHUB_ONLY = ("GITHUB_STEP_SUMMARY", "GITHUB_ENV", "GITHUB_OUTPUT")


def _stages(pipeline):
    for item in pipeline["pipeline"]["stages"]:
        for part in item.get("parallel", [item]):
            yield part["stage"]


def _steps(pipeline):
    for stage in _stages(pipeline):
        for item in stage["spec"]["execution"]["steps"]:
            if "step" in item:
                yield item["step"]


def _condition_kind(condition):
    if "failure()" in condition:
        return "runs only on failure"
    if "always()" in condition:
        return "always runs"
    return "step condition"


def _step_name(step):
    return (
        step.get("name")
        or step.get("uses")
        or step.get("run", "").strip().split("\n")[0][:60]
    )


def losses(workflow_text, converted_text):
    """Return a list of {kind, where} for one workflow."""
    if not converted_text.strip():
        return [{"kind": "converter error", "where": "whole workflow"}]
    workflow = yaml.safe_load(workflow_text)
    steps = list(_steps(yaml.safe_load(converted_text)))
    # The converter names unnamed steps itself, so match conditions by count.
    kept = sum("when" in s for s in steps)
    found = []
    for job_name, job in workflow["jobs"].items():
        if job.get("if"):
            found.append({"kind": "job condition", "where": job_name})
        if job.get("needs"):
            found.append({"kind": "job order", "where": job_name})
        for step in job.get("steps", []):
            where = f"{job_name}: {_step_name(step)}"
            condition = str(step.get("if", ""))
            if condition and not kept:
                found.append({"kind": _condition_kind(condition), "where": where})
            if "working-directory" in step:
                found.append({"kind": "step folder", "where": where})
            if (
                step.get("continue-on-error")
                and "failureStrategies" not in converted_text
            ):
                found.append({"kind": "continue on error", "where": where})
    if "${{" in converted_text:
        found.append(
            {"kind": "unresolved GitHub expression", "where": "converted file"}
        )
    if any(name in converted_text for name in GITHUB_ONLY):
        found.append({"kind": "GitHub-only output file", "where": "converted file"})
    return found


def uses_secrets(workflow_text):
    return bool(re.search(r"\bsecrets\.", workflow_text))
