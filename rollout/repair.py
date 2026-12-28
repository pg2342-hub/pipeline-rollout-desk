"""Check a pipeline Claude repaired against the GitHub workflow it replaces.

Every command must be there line for line, in a step that runs under the same
rule. Versions to test against, variables, services, setup actions and job
order must match too. Lines Claude adds are limited to a short list of safe
forms, and any rule this file does not understand is refused, so a person has
to look at it.
"""

import re

import yaml

from rollout.check import GITHUB_ONLY, _stages, _step_name

NODE20 = re.compile(
    r"actions/(setup-python@v5|setup-node@v[45]|upload-artifact@v4|setup-java@v4)"
)
MATRIX = re.compile(r"\$\{\{\s*matrix\.([\w-]+)\s*\}\}")
HASH_FILES = re.compile(r"hashFiles\('([^']+)'\)\s*(==|!=)\s*''")
PATH = r"""["']?([\w./*-]+)["']?"""
# Forms that stop the step when a file is missing.
SKIP_IF_MISSING = [
    re.compile(rf"if \[ ! -[fe] {PATH} \]; then (?:echo [^;]*; )?exit 0; fi"),
    re.compile(
        rf"if ! (?:ls|compgen -G) {PATH} (?:> ?/dev/null(?: 2>&1)?); then (?:echo [^;]*; )?exit 0; fi"
    ),
    re.compile(rf"\[ -[fe] {PATH} \] \|\| (?:exit 0|\{{ echo [^;]*; exit 0; \}})"),
]
SKIP_IF_PRESENT = [
    re.compile(rf"if \[ -[fe] {PATH} \]; then (?:echo [^;]*; )?exit 0; fi"),
]
SAFE = [
    re.compile(r"cd [\w./-]+"),
    re.compile(r"set -[eux]+(?: -o pipefail)?"),
    re.compile(r"echo [^;|&$`<>]*"),
    re.compile(rf"(?:export )?(?:{'|'.join(GITHUB_ONLY)})=[\w./$\"()-]+"),
    re.compile(rf"(?:touch|cat) \"?\$\{{?(?:{'|'.join(GITHUB_ONLY)})\}}?\"?"),
]


def _matrix(text):
    """Harness does not allow a dash in a matrix name, so compare names without it."""
    text = MATRIX.sub(r"<+matrix.\1>", str(text))
    return re.sub(r"<\+matrix\.([\w-]+)>", lambda m: f"<+matrix.{_axis(m[1])}>", text)


def _axis(name):
    return re.sub(r"[\W_]", "", name)


def _flat(text):
    return re.sub(r"\s+", " ", str(text)).strip()


def _lines(command):
    """Whole command lines, with continuations and multi-line ifs joined."""
    text = re.sub(r"\\\n", " ", str(command))
    text = _matrix(text)
    lines, block = [], []
    for raw in text.splitlines():
        line = _flat(raw)
        if not line or line.startswith("#"):
            continue
        if block or re.match(r"if .*; then$", line):
            block.append(line)
            if line == "fi":
                joined = "; ".join(block).replace("then; ", "then ")
                lines.append(joined)
                block = []
            continue
        lines.append(line)
    return lines + block


def _env(*levels):
    merged = {}
    for level in levels:
        merged |= level.get("env") or {}
    return {k: _matrix(v) for k, v in merged.items()}


def _stage_env(pipeline, stage):
    found = {}
    for level in (pipeline, stage):
        for item in level.get("variables") or []:
            found[item["name"]] = str(item["value"])
    return found


def problems(workflow_text, pipeline_text):
    try:
        whole = yaml.safe_load(pipeline_text)
        stages = list(_stages(whole))
        steps = {s["identifier"]: _stage_steps(s) for s in stages}
        order = [s["identifier"] for s in stages]
    except (yaml.YAMLError, KeyError, TypeError, AttributeError) as error:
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
    workflow = yaml.safe_load(workflow_text)
    if len(stages) != len(workflow["jobs"]):
        found.append("needs one stage for each job, in the same order")
        return found
    if any("parallel" in x for x in whole["pipeline"]["stages"]) and any(
        j.get("needs") for j in workflow["jobs"].values()
    ):
        found.append("runs jobs side by side that must run in order")
    for (name, job), stage, key in zip(
        workflow["jobs"].items(), stages, order, strict=True
    ):
        env = _stage_env(whole["pipeline"], stage)
        found += _job_problems(name, workflow, job, stage, steps[key], env)
    return found


def _stage_steps(stage):
    return [i["step"] for i in stage["spec"]["execution"]["steps"] if "step" in i]


def _job_problems(name, workflow, job, stage, steps, stage_env):
    found = []
    if job.get("if"):
        found.append(
            f"{name}: has a rule about when the job runs; a person must move it"
        )
    if stage.get("when"):
        found.append(f"{name}: the stage has a rule the job does not")
    axes = (job.get("strategy") or {}).get("matrix") or {}
    moved = (stage.get("strategy") or {}).get("matrix") or {}
    moved = {_axis(k): [str(v) for v in values or []] for k, values in moved.items()}
    for axis, values in axes.items():
        if [str(v) for v in values] != moved.get(_axis(axis)):
            found.append(f"{name}: matrix {axis} must be {values}")
    images = [s["spec"].get("image") for s in steps if s["type"] == "Background"]
    for service in (job.get("services") or {}).values():
        if service["image"] not in images:
            found.append(f"{name}: service {service['image']} missing")
    used = {}
    for step in steps:
        if step["type"] == "Action":
            inputs = step["spec"].get("with") or {}
            used.setdefault(step["spec"]["uses"].split("@")[0], []).append(
                {k: _matrix(v) for k, v in inputs.items()}
            )
    runs = [s for s in steps if s["type"] == "Run"]
    position = 0
    for step in job.get("steps", []):
        if "uses" in step:
            action = step["uses"].split("@")[0]
            left_out = ("actions/checkout", "actions/upload-artifact")
            inputs = {k: _matrix(v) for k, v in (step.get("with") or {}).items()}
            inputs.pop("cache", None)
            if action not in left_out and not any(
                inputs.items() <= other.items() for other in used.get(action, [])
            ):
                found.append(f"{name}: action {action} missing or set up differently")
            continue
        wanted = _lines(step["run"])
        where = f"{name}: {_step_name(step)}"
        match = next(
            (i for i in range(position, len(runs)) if _holds(runs[i], wanted)), None
        )
        if match is None:
            found.append(f"command missing, changed or out of order in {where}")
            continue
        position = match + 1
        env = stage_env | {
            k: _matrix(v)
            for k, v in (runs[match]["spec"].get("envVariables") or {}).items()
        }
        for key, value in _env(workflow, job, step).items():
            if env.get(key) != value:
                found.append(f"variable {key} must be {value!r} in {where}")
        found += [f"{p} in {where}" for p in _step_problems(step, runs[match], wanted)]
    return found


def _holds(step, wanted):
    lines = _lines(step["spec"].get("command", ""))
    return bool(wanted) and all(w in lines for w in wanted)


def _step_problems(step, moved, wanted):
    found = []
    condition = str(step.get("if", "")).replace("${{", "").replace("}}", "").strip()
    status = (moved.get("when") or {}).get("stageStatus", "Success")
    if (moved.get("when") or {}).get("condition"):
        found.append(
            "has a Harness condition; test for the file in the command instead"
        )
    files = HASH_FILES.findall(condition)
    if condition == "always()":
        needed = "All"
    elif condition == "failure()":
        needed = "Failure"
    else:
        needed = "Success"
        if condition and HASH_FILES.sub("", condition).strip():
            found.append(f"the rule {condition!r} needs a person")
    if status != needed:
        found.append(f"must run when the stage status is {needed}, not {status}")
    if bool(step.get("continue-on-error")) != bool(moved.get("failureStrategies")):
        found.append("continue on error differs")
    lines = _lines(moved["spec"].get("command", ""))
    if [x for x in lines if x in wanted] != wanted:
        found.append("the order of the commands changed")
    before = lines[: lines.index(wanted[0])]
    guards = []
    for line in [x for x in lines if x not in wanted]:
        guard = _guard(line)
        if guard:
            guards.append(guard)
            if line not in before:
                found.append("the file check must come before the command")
        elif not any(p.fullmatch(line) for p in SAFE):
            found.append(f"added line not allowed: {line[:80]}")
    if sorted(guards) != sorted(files):
        found.append(f"must run only when {condition or 'always'}")
    folder = step.get("working-directory")
    folders = [x[3:].strip("./") for x in before if x.startswith("cd ")]
    if folders != ([folder.strip("./")] if folder else []):
        found.append(f"must run in folder {folder or 'top'}")
    for name in GITHUB_ONLY:
        text = moved["spec"].get("command", "")
        env = moved["spec"].get("envVariables") or {}
        if name in text and name not in env and not re.search(rf"{name}=", text):
            found.append(f"writes to {name}, which Harness does not set,")
    return found


def _guard(line):
    for pattern in SKIP_IF_MISSING:
        if match := pattern.fullmatch(line):
            return match[1], "!="
    for pattern in SKIP_IF_PRESENT:
        if match := pattern.fullmatch(line):
            return match[1], "=="
    return None
