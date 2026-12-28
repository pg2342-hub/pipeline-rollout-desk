"""Check a pipeline Claude repaired against the GitHub workflow it replaces.

A repaired pipeline is refused unless every command, condition and folder in
the workflow can be found in it. Claude writes the repair; this file decides
whether it may go into a wave.
"""

import re

import yaml

from rollout.check import GITHUB_ONLY, _step_name, _steps

NODE20 = re.compile(
    r"actions/(setup-python@v5|setup-node@v[45]|upload-artifact@v4|setup-java@v4)"
)


def _flat(text):
    return re.sub(r"\s+", " ", str(text)).strip()


def _wanted_commands(step):
    # Matrix values change spelling on Harness, so compare around them.
    for line in step["run"].splitlines():
        for part in re.split(r"\$\{\{.*?\}\}", line):
            if len(_flat(part)) > 3 and not part.strip().startswith("#"):
                yield _flat(part)


def problems(workflow_text, pipeline_text):
    try:
        steps = list(_steps(yaml.safe_load(pipeline_text)))
    except (yaml.YAMLError, KeyError, TypeError) as error:
        return [f"not a readable pipeline: {error}"]
    found = []
    if NODE20.search(pipeline_text):
        found.append(
            "uses an action built for node20, which this account cannot run yet"
        )
    if "${{" in pipeline_text:
        found.append("still holds a GitHub expression")
    if "secrets." in pipeline_text:
        found.append("uses a secret; projects with secrets are held")
    commands = {s["identifier"]: _flat(s["spec"].get("command", "")) for s in steps}
    for name in GITHUB_ONLY:
        for step in steps:
            text = str(step["spec"].get("command", ""))
            env = step["spec"].get("envVariables") or {}
            if name in text and name not in env and not re.search(rf"{name}=", text):
                found.append(
                    f"{step['identifier']} writes to {name}, which Harness does not set"
                )
    for job in yaml.safe_load(workflow_text)["jobs"].values():
        for step in job.get("steps", []):
            if "run" not in step:
                continue
            wanted = list(_wanted_commands(step))
            match = [
                s for s in steps if all(w in commands[s["identifier"]] for w in wanted)
            ]
            if not match:
                found.append(f"command missing: {_step_name(step)}")
                continue
            found += _condition_problems(step, match)
            folder = step.get("working-directory")
            if folder and not any(folder in commands[s["identifier"]] for s in match):
                found.append(f"folder {folder} missing: {_step_name(step)}")
            if step.get("continue-on-error") and not any(
                s.get("failureStrategies") for s in match
            ):
                found.append(f"continue on error missing: {_step_name(step)}")
    return found


def _condition_problems(step, match):
    condition = str(step.get("if", ""))
    if not condition:
        return []
    when = [(s.get("when") or {}).get("stageStatus") for s in match]
    name = _step_name(step)
    if "always()" in condition and "All" not in when:
        return [f"must always run (stageStatus All): {name}"]
    if "failure()" in condition and "Failure" not in when:
        return [f"must run only on failure (stageStatus Failure): {name}"]
    for path in re.findall(r"hashFiles\('([^']+)'\)", condition):
        if not any(
            path in str(s["spec"].get("command", "")) + str(s.get("when"))
            for s in match
        ):
            return [f"must check that {path} exists: {name}"]
    return []
