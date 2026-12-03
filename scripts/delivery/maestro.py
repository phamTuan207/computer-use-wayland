"""Reuse the Maestro CLI against a temporary store from the current ledger head."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from core import iso, matches, require, when
from github import Unavailable


class Maestro:
    def __init__(self, config, budget):
        self.cli = config.get("maestro")
        self.roles = config["roles"]
        self.budget = budget

    def run(self, args, state=None, task=None, sweep=False):
        if not self.cli:
            raise Unavailable("the Maestro ticket CLI is not configured")
        with TemporaryDirectory(prefix="delivery-maestro-") as store:
            if state:
                (Path(store) / f"{task}.json").write_text(json.dumps(state), encoding="utf-8")
            result = subprocess.run([sys.executable, "-B", self.cli, "--store", store, *args],
                                    capture_output=True, timeout=self.budget(), check=False)
            if sweep:
                if result.returncode not in {0, 1} or (result.returncode == 1
                                                       and not result.stdout.startswith(b"OVERDUE ")):
                    raise Unavailable("Maestro sweep did not return a valid result")
                return result.returncode == 1
            require(result.returncode == 0, "Maestro rejected the grading transition")
            return json.loads((Path(store) / f"{task}.json").read_text(encoding="utf-8"))

    def open(self, msg, start):
        if msg["grader"] == "none":
            return None
        grader, _, family = msg["grader"].partition("/")
        author = self.roles[msg["worker"]].get("family")
        account = self.roles.get(grader, {})
        require(grade_eligible(account, family) and grader != msg["worker"]
                and author and author != family, "grader must be authenticated and from another CLI family")
        hours = (when(msg["report_by"]) - start).total_seconds() / 3600
        return self.run(["open", "--task", msg["task"], "--contract-hash", msg["contract"],
                         "--author", msg["worker"], "--author-family", author, "--grader", grader,
                         "--grader-family", family, "--hours", str(hours), "--now", iso(start)],
                        task=msg["task"])

    def advance(self, ticket, msg, at):
        state = ticket["maestro"]
        if not state:
            return
        kind = msg["type"]
        args = ["--task", state["task"], "--now", iso(at)]
        if kind == "RESULT" and state["state"] == "open":
            sha = msg["evidence_ref"].split("@", 1)[1].split("/", 1)[0]
            args += ["--author", msg["from"], "--sha", sha, "--evidence", msg["evidence_ref"]]
            operation = "submit"
        elif kind in {"GRADE_ACK", "GRADE_VERDICT"}:
            operation = "ack" if kind == "GRADE_ACK" else "verdict"
            args += ["--grader", msg["from"], "--sha", msg["commit"]]
            if operation == "verdict":
                args += ["--result", msg["verdict"]]
        else:
            return
        ticket["maestro"] = self.run([operation, *args], state, state["task"])

    def overdue(self, ticket, now):
        state = ticket["maestro"]
        return bool(state and self.run(["sweep", "--now", iso(now)], state, state["task"], sweep=True))


def grade_eligible(account, family):
    return (matches(r"[A-Za-z0-9_-]+", family) and account.get("family") == family
            and "grader" in account.get("permissions", []))
