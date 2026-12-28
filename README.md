# Pipeline rollout desk

Moves my own public projects from GitHub Actions to Harness in waves. An agent repairs what the automatic converter broke, writes the customer update and proposes the next wave. A person approves each wave by merging it.

The results are at [pranavgudise.dev/pipeline-rollout-desk](https://pranavgudise.dev/pipeline-rollout-desk/).

## Results so far

| | Projects |
|---|---|
| With a GitHub workflow | 105 |
| Converted by `harness-migrate` 0.46.1 | 102 |
| Converted with something lost | 57 |
| Wave 1, run as converted, apart from how each pipeline fetches its code | 0 of 10 passed |
| Wave 1, after one change | 10 of 10 passed, 133 tests |
| Wave 2, first run | 8 of 10 passed |
| Wave 2, after one more fix | 9 of 10 passed, 322 tests |
| Used, meaning started by a push or a schedule | 0 |

All ten first runs failed for one reason. The converter keeps GitHub actions built for node20, and on a new account the GitHub Action step runs node16 and older until Harness Support turns on `CI_GHA_USE_NEKTOS_V2`. The change was to use `setup-python@v4`.

In wave 2, `clinic-voice-agent` failed because it sets up Node and Python and only the first stayed on the path. `rollout/move.py` now puts the second one there. `vendor-onboarding-kit` still fails: its committed sample file is out of date, and the same check has failed on GitHub since December 15. It is not counted as live.

In one held project the "Roll back" step runs only when a release fails, and the converted step carries no such rule. By the documented default it would run after a good release and be skipped after a bad one. I found that by reading the converted file. It has not been run, and releases are not part of this move.

## How it works

1. `rollout/check.py` compares each workflow with the converter's pipeline and lists what was lost.
2. `rollout/plan.py` sorts projects into waves. Five that use secrets are held.
3. `rollout/agent.py` gives Claude the live account through Harness's own MCP server, in read-only mode, plus tools that can only write a proposal. `rollout/repair.py` refuses a repaired pipeline unless every command is there line for line under the same rule, with the same variables, services and versions. A rule it does not know goes to a person. An update with a wrong count or a run that does not exist is refused too.
4. The proposal becomes a pull request. Merging it starts `rollout/move.py`, which puts the pipelines on Harness, runs them and counts the tests that ran. `data/expected_tests.json` holds the count for each project from running its own test command on a fresh clone outside Harness.

Harness has no access to the GitHub account. The repositories are public, so each pipeline clones its own.

## Run it

```
pip install -r requirements.txt
python -m rollout.plan
python -m pytest -q
python scripts/build_demo.py
```

`rollout.move` and `rollout.agent` also need `HARNESS_API_KEY`, and the agent needs `ANTHROPIC_API_KEY` and Node 20 or newer.
