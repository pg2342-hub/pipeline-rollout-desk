import pathlib

from rollout.check import losses, uses_secrets
from rollout.plan import build

DATA = pathlib.Path(__file__).resolve().parent.parent / "data"


def read(kind, name):
    return (DATA / kind / f"{name}.yml").read_text()


def test_rollback_step_loses_its_failure_rule():
    found = losses(
        read("workflows", "freight-appointment-agent"),
        read("converted", "freight-appointment-agent"),
    )
    assert {"kind": "runs only on failure", "where": "release: Roll back"} in found


def test_clean_conversion_has_no_findings():
    assert (
        losses(
            read("workflows", "fda-predicate-finder"),
            read("converted", "fda-predicate-finder"),
        )
        == []
    )


def test_empty_output_is_a_converter_error():
    assert (
        losses(read("workflows", "minutes-agent"), "")[0]["kind"] == "converter error"
    )


def test_projects_with_secrets_are_held():
    assert uses_secrets("x: ${{ secrets.TOKEN }}")
    assert all(r["wave"] == "held" for r in build() if r["secrets"])


def test_first_waves_hold_only_clean_projects():
    assert all(not r["losses"] for r in build() if r["wave"][0] in "12")
