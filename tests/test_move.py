import pathlib

import yaml

from rollout.move import adapt

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCOPE = {"orgIdentifier": "default", "projectIdentifier": "demo"}


def steps(project, **kwargs):
    text = (ROOT / f"data/converted/{project}.yml").read_text()
    pipeline = yaml.safe_load(adapt(project, text, SCOPE, **kwargs))["pipeline"]
    stage = pipeline["stages"][0]["stage"]
    return pipeline, stage, [s["step"] for s in stage["spec"]["execution"]["steps"]]


def test_clones_the_public_repo_without_a_connector():
    pipeline, stage, found = steps("kickoff-tracking-audit")
    assert pipeline["identifier"] == "kickoff_tracking_audit"
    assert pipeline["projectIdentifier"] == "demo"
    assert "properties" not in pipeline
    assert stage["spec"]["cloneCodebase"] is False
    assert "pg2342-hub/kickoff-tracking-audit.git" in found[0]["spec"]["command"]


def test_only_the_action_version_changes():
    _, _, fixed = steps("kickoff-tracking-audit")
    _, _, raw = steps("kickoff-tracking-audit", fix_actions=False)
    assert raw[1]["spec"].pop("uses") == "actions/setup-python@v5"
    assert fixed[1]["spec"].pop("uses") == "actions/setup-python@v4"
    assert raw == fixed


def test_second_language_is_put_on_the_path():
    text = (ROOT / "waves/next/pipelines/clinic-voice-agent.yml").read_text()
    pipeline = yaml.safe_load(adapt("clinic-voice-agent", text, SCOPE))["pipeline"]
    found = pipeline["stages"][0]["stage"]["spec"]["execution"]["steps"]
    command = {s["step"]["name"]: s["step"]["spec"].get("command") for s in found}
    assert "PATH" not in command["Scheduler and Worker tests"]
    assert command["script2"].startswith(
        'export PATH="$(ls -d /opt/hostedtoolcache/Python/3.12*/x64/bin'
    )
    assert command["script2"].endswith("pytest -q")


def test_one_language_needs_no_path_change():
    _, _, found = steps("kickoff-tracking-audit")
    assert not any("PATH" in str(s["spec"].get("command")) for s in found)
