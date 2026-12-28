"""Write the customer update and prepare the next wave: python -m rollout.agent

Claude reads the Harness account through Harness's own MCP server, which runs
read-only here. Its other tools can only write files into waves/next. Nothing
moves until a person merges those files.
"""

import asyncio
import datetime
import json
import os
import pathlib
import re

from anthropic import AsyncAnthropic, beta_async_tool
from anthropic.lib.tools.mcp import async_mcp_tool
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from rollout.account import executions, summarise
from rollout.check import losses
from rollout.harness import Harness
from rollout.repair import problems

ROOT = pathlib.Path(__file__).resolve().parent.parent
NEXT = ROOT / "waves/next"
MODEL = "claude-opus-5-6"
MCP_PACKAGE = "harness-mcp-v2@3.2.47"
READ_TOOLS = {"harness_list", "harness_get", "harness_diagnose", "harness_schema"}
WAVE_LIMIT = 10
SYSTEM = """You run a customer's move from GitHub Actions to Harness. The customer \
is one person with about a hundred small public repositories. The move covers tests \
and checks only, never releases.

Do two things, then stop.

1. Prepare the next wave. Pick at most 10 projects that are not on Harness yet. \
Include some that the converter damaged, because leaving every hard one for last \
hides the real work. Read each damaged project's files, write a repaired pipeline \
and save it. A checker compares it with the original workflow and tells you what is \
missing. Projects marked held use secrets and stay out.
2. Write the update the customer reads. Check the live account before you write, and \
open any failed run you mention so that you name its actual cause. Live means the \
last run on Harness passed. Used means a passing run was started by a push or a schedule. Say plainly when projects are live and unused.

Facts about this account that the documents do not make obvious: the GitHub Action \
step runs actions built for node16 and older until Harness Support turns on the \
CI_GHA_USE_NEKTOS_V2 flag, which has not happened here, so setup-python@v5 becomes \
setup-python@v4, setup-node@v4 becomes setup-node@v3 and upload-artifact has no \
working version, which means that step is left out and named in your reason. Matrix \
values are written <+matrix.name>, with the axes under the stage's strategy. The \
rollout adds the step that clones the repository, so do not add one. For a condition \
on whether a file exists, test for the file at the start of the command and exit 0 \
when it is missing. Keep one stage per job in the same order, every command on its \
own line exactly as written, and every variable, service and matrix value.

Write for a busy person: short plain sentences, no dashes, no praise."""


def read_json(name, default):
    path = ROOT / "data" / name
    return json.loads(path.read_text()) if path.exists() else default


class Desk:
    """The state the tools share, and the rules they enforce."""

    def __init__(self, runs):
        self.runs = {r["run"]: r for r in runs}
        self.on_harness = summarise(runs)
        self.plan = {r["project"]: r for r in read_json("plan.json", [])}
        self.saved = {}
        self.wave = None
        self.update = None

    def counts(self):
        rows = self.on_harness.values()
        return {
            "on_harness": len(rows),
            "live": sum(r["live"] for r in rows),
            "used": sum(r["used"] for r in rows),
            "total": len(self.plan),
        }

    def workflow(self, project):
        return (ROOT / f"data/workflows/{project}.yml").read_text()

    def converted(self, project):
        path = ROOT / f"data/converted/{project}.yml"
        return path.read_text() if path.exists() else ""

    def save(self, project, text):
        if project not in self.plan:
            return ["unknown project"]
        if self.plan[project]["wave"] == "held":
            return ["held: this project uses secrets"]
        found = problems(self.workflow(project), text)
        if not found:
            self.saved[project] = text
        return found

    def propose(self, projects, reason):
        found = []
        if not 1 <= len(projects) <= WAVE_LIMIT:
            found.append(f"a wave holds 1 to {WAVE_LIMIT} projects")
        for name in projects:
            row = self.plan.get(name)
            if not row:
                found.append(f"{name}: unknown project")
            elif name in self.on_harness:
                found.append(f"{name}: already on Harness")
            elif row["wave"] == "held":
                found.append(f"{name}: held, it uses secrets")
            elif row["losses"] and name not in self.saved:
                found.append(f"{name}: damaged by the converter and not repaired yet")
        if not found:
            self.wave = {"projects": sorted(projects), "reason": reason}
        return found

    def write_update(self, update):
        found = []
        counts = self.counts()
        for key in ("on_harness", "live", "used"):
            if update[key] != counts[key]:
                found.append(
                    f"{key} is {counts[key]} on the account, not {update[key]}"
                )
        if not self.wave:
            found.append("propose the next wave first")
        for risk in update["risks"]:
            for run in risk["runs"]:
                if run not in self.runs:
                    found.append(f"run {run} is not on the account")
        if re.search(r"[\u2013\u2014]", json.dumps(update, ensure_ascii=False)):
            found.append("no dashes")
        if not found:
            self.update = update
        return found


def answer(found, done):
    return "Refused:\n" + "\n".join(found) if found else done


def own_tools(desk):
    @beta_async_tool
    async def rollout_state() -> str:
        """Counts, the projects already on Harness, and every project still to move."""
        waiting = {
            name: sorted({x["kind"] for x in row["losses"]}) or "clean"
            for name, row in desk.plan.items()
            if name not in desk.on_harness and row["wave"] != "held"
        }
        held = [n for n, r in desk.plan.items() if r["wave"] == "held"]
        return json.dumps(
            {
                "counts": desk.counts(),
                "on_harness": desk.on_harness,
                "waiting": waiting,
                "held": held,
                "tests_expected": read_json("expected_tests.json", {}),
                "rollout_runs": read_json("runs.json", []),
            }
        )

    @beta_async_tool
    async def project_files(project: str) -> str:
        """The GitHub workflow, the converter's pipeline and what the converter lost.

        Args:
            project: Project name as listed by rollout_state.
        """
        if project not in desk.plan:
            return "unknown project"
        old, new = desk.workflow(project), desk.converted(project)
        lost = json.dumps(losses(old, new))
        return f"LOST: {lost}\n\nWORKFLOW:\n{old}\n\nCONVERTED:\n{new or '(converter error)'}"

    @beta_async_tool
    async def save_repaired_pipeline(project: str, pipeline_yaml: str) -> str:
        """Save a repaired Harness pipeline. Refused if a command, rule or variable differs.

        Args:
            project: Project name.
            pipeline_yaml: The whole pipeline file.
        """
        return answer(desk.save(project, pipeline_yaml), "Saved.")

    @beta_async_tool
    async def propose_wave(projects: list[str], reason: str) -> str:
        """Propose the next wave. A person approves it before anything runs.

        Args:
            projects: Up to 10 project names.
            reason: Two or three sentences on why these, naming any step left out.
        """
        return answer(desk.propose(projects, reason), "Proposed.")

    tools = [rollout_state, project_files, save_repaired_pipeline, propose_wave]
    # The update has nested fields, so its schema is written out.
    tools.append(update_tool(desk))
    return tools


def update_tool(desk):
    text = {"type": "string"}
    risk = {
        "type": "object",
        "properties": {
            "risk": text,
            "cause": text,
            "runs": {"type": "array", "items": text},
        },
        "required": ["risk", "cause", "runs"],
        "additionalProperties": False,
    }
    action = {
        "type": "object",
        "properties": {
            "who": text,
            "action": text,
            "by": {
                "type": "string",
                "description": "a date, or an event in lower case",
            },
        },
        "required": ["who", "action", "by"],
        "additionalProperties": False,
    }
    schema = {
        "type": "object",
        "properties": {
            "headline": text,
            "on_harness": {"type": "integer"},
            "live": {"type": "integer"},
            "used": {"type": "integer"},
            "what_changed": {"type": "array", "items": text},
            "risks": {"type": "array", "items": risk},
            "next_actions": {"type": "array", "items": action},
        },
        "required": [
            "headline",
            "on_harness",
            "live",
            "used",
            "what_changed",
            "risks",
            "next_actions",
        ],
        "additionalProperties": False,
    }

    @beta_async_tool(
        name="write_update",
        description="Write the customer update. Refused if a count or run id is wrong. "
        "Each risk cites the Harness run ids that show it.",
        input_schema=schema,
    )
    async def write_update(**update) -> str:
        return answer(desk.write_update(update), "Written.")

    return write_update


def render(update, wave, today):
    lines = [
        f"# Update, {today}",
        "",
        update["headline"],
        "",
        "On Harness: {on_harness}. Live: {live}. Used: {used}.".format(**update),
        "",
        "## What changed",
        "",
        *[f"- {x}" for x in update["what_changed"]],
        "",
        "## At risk",
        "",
    ]
    for r in update["risks"]:
        shown = ", ".join(r["runs"][:2])
        more = f" and {len(r['runs']) - 2} more" if len(r["runs"]) > 2 else ""
        runs = f" (run {shown}{more})" if r["runs"] else ""
        lines.append(f"- {r['risk']} {r['cause']}{runs}")
    lines += ["", "## Who acts next", ""]
    lines += [
        f"- {a['who']} ({a['by']}): {a['action']}" for a in update["next_actions"]
    ]
    lines += ["", "## Next wave, waiting for approval", "", wave["reason"], ""]
    lines += [f"- {p}" for p in wave["projects"]]
    return "\n".join(lines) + "\n"


async def ask(desk, today):
    server = StdioServerParameters(
        command="npx",
        args=["-y", MCP_PACKAGE],
        env={
            "PATH": os.environ["PATH"],
            "HOME": os.environ["HOME"],
            "HARNESS_API_KEY": os.environ["HARNESS_API_KEY"],
            "HARNESS_READ_ONLY": "true",
        },
    )
    trace, usage = [], []
    async with stdio_client(server) as (read, write), ClientSession(read, write) as mcp:
        await mcp.initialize()
        listed = (await mcp.list_tools()).tools
        reading = [async_mcp_tool(t, mcp) for t in listed if t.name in READ_TOOLS]
        runner = AsyncAnthropic().beta.messages.tool_runner(
            model=MODEL,
            max_tokens=16000,
            max_iterations=40,
            system=SYSTEM,
            output_config={"effort": "medium"},
            cache_control={"type": "ephemeral"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            tools=reading + own_tools(desk),
            messages=[{"role": "user", "content": f"Today is {today}. Start."}],
        )
        async for message in runner:
            usage.append(message.usage.to_dict())
            for block in message.content:
                if block.type == "tool_use":
                    trace.append({"tool": block.name, "input": block.input})
                    print(block.name, json.dumps(block.input)[:160])
            if message.stop_reason not in ("tool_use", "end_turn"):
                print("stopped:", message.stop_reason)
    return trace, usage


def cost(usage):
    price = {
        "input_tokens": 4,
        "cache_creation_input_tokens": 5,
        "cache_read_input_tokens": 0.2,
        "output_tokens": 20,
    }
    return sum((u.get(k) or 0) * p for u in usage for k, p in price.items()) / 1e6


def main():
    today = datetime.datetime.now(datetime.UTC).date().isoformat()
    desk = Desk(executions(Harness()))
    trace, usage = asyncio.run(ask(desk, today))
    print(f"cost ${cost(usage):.2f}, {len(trace)} tool calls, {desk.counts()}")
    if not (desk.wave and desk.update):
        raise SystemExit(
            "Claude stopped before it proposed a wave and wrote the update"
        )
    (NEXT / "pipelines").mkdir(parents=True, exist_ok=True)
    for name in desk.wave["projects"]:
        if name in desk.saved:
            (NEXT / f"pipelines/{name}.yml").write_text(desk.saved[name])
    (NEXT / "wave.json").write_text(json.dumps(desk.wave, indent=1) + "\n")
    (NEXT / "update.md").write_text(render(desk.update, desk.wave, today))
    (NEXT / "trace.json").write_text(
        json.dumps({"calls": trace, "cost": round(cost(usage), 3)}, indent=1) + "\n"
    )


if __name__ == "__main__":
    main()
