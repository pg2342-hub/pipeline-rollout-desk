import pytest

from rollout.agent import Desk
from rollout.repair import problems

WORKFLOW = """
jobs:
  test:
    strategy:
      matrix:
        py-version: ["3.10", "3.12"]
    services:
      db: {image: "postgres:16"}
    env: {MODE: fast}
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: {python-version: "${{ matrix.py-version }}"}
      - run: pytest -q
      - name: Gate
        if: hashFiles('runs/final.jsonl') != ''
        working-directory: app
        run: python gate.py --k ${{ matrix.py-version }}
      - name: Undo
        if: failure()
        run: ./undo.sh
"""

PIPELINE = """
pipeline:
  stages:
    - stage:
        identifier: test
        strategy: {matrix: {pyversion: ["3.10", "3.12"]}}
        spec:
          execution:
            steps:
              - step: {identifier: db, type: Background, spec: {image: "postgres:16"}}
              - step:
                  identifier: py
                  type: Action
                  spec:
                    uses: actions/setup-python@v4
                    with: {python-version: <+matrix.pyversion>}
              - step:
                  identifier: a
                  type: Run
                  spec:
                    envVariables: {MODE: fast}
                    command: pytest -q
              - step:
                  identifier: b
                  type: Run
                  spec:
                    envVariables: {MODE: fast}
                    command: |
                      if [ ! -f runs/final.jsonl ]; then echo "missing"; exit 0; fi
                      cd app
                      python gate.py --k <+matrix.pyversion>
              - step:
                  identifier: c
                  type: Run
                  when: {stageStatus: Failure}
                  spec:
                    envVariables: {MODE: fast}
                    command: ./undo.sh
"""


def test_a_faithful_repair_is_accepted():
    assert problems(WORKFLOW, PIPELINE) == []


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ("command: pytest -q", "command: pytest -q || true", "command missing"),
        ("command: pytest -q", "command: echo pytest -q", "command missing"),
        ("command: pytest -q", 'command: "# pytest -q"', "command missing"),
        ("command: pytest -q", 'command: "exit 0\\npytest -q"', "not allowed: exit 0"),
        (
            "                  identifier: a\n",
            "                  identifier: a\n                  when: {stageStatus: Failure}\n",
            "stage status is Success, not Failure",
        ),
        ("[ ! -f runs", "[ -f runs", "must run only when hashFiles"),
        (
            'if [ ! -f runs/final.jsonl ]; then echo "missing"; exit 0; fi',
            "set -e",
            "must run only when",
        ),
        ("cd app", "cd other", "must run in folder app"),
        (
            "stageStatus: Failure",
            "stageStatus: All",
            "stage status is Failure, not All",
        ),
        (
            "<+matrix.pyversion>\n              - step:\n                  identifier: c",
            "3\n              - step:\n                  identifier: c",
            "command missing",
        ),
        ('["3.10", "3.12"]', '["3.12"]', "matrix py-version must be"),
        ('image: "postgres:16"', "image: redis", "service postgres:16 missing"),
        ("setup-python@v4", "setup-node@v3", "setup-python missing"),
        ("setup-python@v4", "setup-python@v5", "built for node20"),
        ("MODE: fast", "MODE: slow", "variable MODE must be 'fast'"),
        ("pipeline:", "not: [a", "not a readable pipeline"),
    ],
)
def test_a_lossy_repair_is_refused(old, new, expected):
    assert old in PIPELINE
    found = problems(WORKFLOW, PIPELINE.replace(old, new))
    assert any(expected in p for p in found), found


def test_rules_it_does_not_know_go_to_a_person():
    branch = WORKFLOW.replace("failure()", "github.ref == 'refs/heads/main'")
    assert any("needs a person" in p for p in problems(branch, PIPELINE))
    job = WORKFLOW.replace(
        "    strategy:", "    if: github.actor == 'x'\n    strategy:"
    )
    assert any("a person must move it" in p for p in problems(job, PIPELINE))


def desk():
    run = {
        "project": "kickoff-tracking-audit",
        "run": "r1",
        "status": "Success",
        "trigger": "MANUAL",
        "started": 1,
        "seconds": 9,
    }
    return Desk([run])


def test_a_wave_refuses_held_moved_and_unrepaired_projects():
    refused = desk().propose(
        ["golive-gate", "kickoff-tracking-audit", "alert-lookback-agent"], "why"
    )
    assert "golive-gate: held, it uses secrets" in refused
    assert "kickoff-tracking-audit: already on Harness" in refused
    assert (
        "alert-lookback-agent: damaged by the converter and not repaired yet" in refused
    )


def test_an_update_with_a_wrong_count_or_run_is_refused():
    d = desk()
    d.wave = {"projects": ["x"], "reason": "why"}
    update = {
        "headline": "h",
        "on_harness": 1,
        "live": 1,
        "used": 1,
        "what_changed": [],
        "risks": [{"risk": "r", "cause": "c", "runs": ["nope"]}],
        "next_actions": [],
    }
    assert d.write_update(update) == [
        "used is 0 on the account, not 1",
        "run nope is not on the account",
    ]
    update |= {"used": 0, "risks": []}
    assert d.write_update(update) == []
