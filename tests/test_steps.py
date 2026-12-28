from rollout.account import summarise
from rollout.steps import count_tests


def test_counts_pytest_and_unittest_output():
    assert count_tests("..........  [100%]\n10 passed in 0.04s\n") == 10
    assert count_tests("\x1b[32m=== 5 passed, 1 warning in 20.5s ===\x1b[0m") == 5
    assert count_tests("Ran 18 tests in 0.001s\n\nOK\n") == 18
    assert count_tests("# tests 15\n# pass 15\n# fail 0\n") == 15
    assert count_tests("      Tests  42 passed (42)\n") == 42
    assert count_tests("checks passed\n") == 0


def run(project, status, trigger="MANUAL", started=1):
    return {
        "project": project,
        "run": f"{project}{started}",
        "status": status,
        "trigger": trigger,
        "started": started,
        "seconds": 1,
    }


def test_live_is_the_last_run_and_used_needs_another_trigger():
    found = summarise(
        [
            run("a", "Failed", started=1),
            run("a", "Success", started=2),
            run("b", "Success", "SCHEDULER_CRON", started=1),
            run("b", "Failed", started=2),
        ]
    )
    assert found["a"]["live"] and not found["a"]["used"] and found["a"]["failed"] == 1
    assert found["b"]["used"] and not found["b"]["live"]
