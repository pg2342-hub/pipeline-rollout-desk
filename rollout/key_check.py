"""Check that both API keys work. Prints status codes and counts only, never a value."""

import os
import sys

import requests

HARNESS = "https://app.harness.io"


def main() -> int:
    key = os.environ["HARNESS_API_KEY"].strip()
    # Personal tokens look like pat.<account id>.<token id>.<secret>.
    parts = key.split(".")
    print(
        f"token kind: {parts[0] if parts[0] in ('pat', 'sat') else 'unknown'}, parts: {len(parts)}"
    )
    if len(parts) != 4:
        return 1
    query = {"accountIdentifier": parts[1]}
    ok = True
    for name, path, extra in (
        ("user", "/ng/api/user/currentUser", {}),
        ("orgs", "/ng/api/organizations", {}),
        ("projects", "/ng/api/projects", {}),
        ("CI license", "/ng/api/licenses/account", {"moduleType": "CI"}),
    ):
        reply = requests.get(
            HARNESS + path, params=query | extra, headers={"x-api-key": key}, timeout=30
        )
        print(f"harness {name}: {reply.status_code}")
        ok = ok and reply.ok
        data = reply.json().get("data") if reply.ok else None
        if name in ("orgs", "projects") and data:
            print(f"  count: {data['totalItems']}")
        if name == "CI license" and data:
            print(f"  edition: {data.get('edition')}, status: {data.get('status')}")
    reply = requests.get(
        "https://api.anthropic.com/v1/models",
        headers={
            "x-api-key": os.environ["ANTHROPIC_API_KEY"],
            "anthropic-version": "2023-06-01",
        },
        timeout=30,
    )
    print(f"claude: {reply.status_code}")
    return 0 if ok and reply.ok else 1


if __name__ == "__main__":
    sys.exit(main())
