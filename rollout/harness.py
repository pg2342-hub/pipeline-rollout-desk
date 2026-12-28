"""Small client for the parts of the Harness API this rollout uses."""

import os

import requests

BASE = "https://app.harness.io"


class HarnessError(Exception):
    pass


class Harness:
    def __init__(self, key=None):
        self.key = (key or os.environ["HARNESS_API_KEY"]).strip()
        self.account = self.key.split(".")[1]
        self.scope = {"accountIdentifier": self.account}
        project = self.call("GET", "/ng/api/projects")["content"][0]["project"]
        self.scope |= {
            "orgIdentifier": project["orgIdentifier"],
            "projectIdentifier": project["identifier"],
        }

    def call(
        self,
        method,
        path,
        body=None,
        params=None,
        missing_ok=False,
        content_type="application/yaml",
    ):
        reply = requests.request(
            method,
            BASE + path,
            params=self.scope | (params or {}),
            data=body,
            headers={"x-api-key": self.key, "Content-Type": content_type},
            timeout=60,
        )
        if missing_ok and reply.status_code in (400, 404):
            return None
        if not reply.ok:
            text = reply.text.replace(self.account, "<account>")
            raise HarnessError(f"{method} {path}: {reply.status_code} {text[:1500]}")
        return reply.json().get("data")

    def save_pipeline(self, identifier, text):
        path = f"/pipeline/api/pipelines/v2/{identifier}"
        if self.call("GET", f"/pipeline/api/pipelines/{identifier}", missing_ok=True):
            return self.call("PUT", path, body=text)
        return self.call("POST", "/pipeline/api/pipelines/v2", body=text)

    def start(self, identifier):
        data = self.call("POST", f"/pipeline/api/pipeline/execute/{identifier}")
        return data["planExecution"]["uuid"]

    def execution(self, run_id):
        data = self.call("GET", f"/pipeline/api/pipelines/execution/v2/{run_id}")
        return data["pipelineExecutionSummary"]
