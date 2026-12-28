import pytest

from rollout.agent import Desk
from rollout.repair import problems

WORKFLOW = """
jobs:
  test:
    steps:
      - uses: actions/checkout@v4
      - run: pytest -q
      - name: Gate
        if: hashFiles('runs/final.jsonl') != ''
        working-directory: app
        run: python gate.py --k ${{ matrix.k }}
      - name: Undo
        if: failure()
        run: ./undo.sh
"""


def pipeline(gate, undo_when="{stageStatus: Failure}"):
    return f"""
pipeline:
  stages:
    - stage:
        spec:
          execution:
            steps:
              - step: {{identifier: a, type: Run, spec: {{command: pytest -q}}}}
              - step: {{identifier: b, type: Run, spec: {{command: "{gate}"}}}}
              - step:
                  identifier: c
                  type: Run
                  when: {undo_when}
                  spec: {{command: ./undo.sh}}
"""


GOOD = "[ -f runs/final.jsonl ] || exit 0; cd app; python gate.py --k <+matrix.k>"


def test_a_faithful_repair_is_accepted():
    assert problems(WORKFLOW, pipeline(GOOD)) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (pipeline("cd app; python gate.py --k 3"), "must check that runs/final.jsonl"),
        (pipeline(GOOD.replace("cd app; ", "")), "folder app missing"),
        (pipeline("echo ok"), "command missing: Gate"),
        (pipeline(GOOD, "{stageStatus: Success}"), "must run only on failure"),
        (pipeline(GOOD.replace("<+matrix.k>", "${{ matrix.k }}")), "GitHub expression"),
        ("not: [a", "not a readable pipeline"),
    ],
)
def test_a_lossy_repair_is_refused(text, expected):
    assert any(expected in p for p in problems(WORKFLOW, text))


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
