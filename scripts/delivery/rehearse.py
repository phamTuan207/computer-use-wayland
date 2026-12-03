#!/usr/bin/env python3
"""Offline F01, F02 and F03 rehearsal using the real delivery state transitions."""

import argparse
import copy
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from core import MARKER, ROOT, add, digest, dump, iso, when
from github import Race
from scan import Scan, blank_index

START = "2030-01-01T09:00:00Z"
SHA = "a" * 40
LATENCY_BAR = 60.0


class LatencyObserver:
    """Record monotonic marks per obligation and classify the delivery bar.

    Only the birth and first action marks decide the 60 second bar. Wall
    timestamps are kept for display and take no part in the measurement.
    """

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.marks = {}

    def _add(self, obligation, kind, wall=None, **fields):
        marks = self.marks.setdefault(obligation, {})
        return marks.setdefault(kind, {"at": self.clock(), "wall": wall, **fields})

    def birth(self, obligation, wall=None):
        return self._add(obligation, "birth", wall)

    def action(self, obligation, actor, wall=None):
        return self._add(obligation, "action", wall, actor=actor)

    def complete(self, obligation, wall=None):
        return self._add(obligation, "complete", wall)

    def classify(self, obligation, authorized=(), fleet_alarm=False):
        marks = self.marks.get(obligation)
        if not marks or "birth" not in marks or "action" not in marks:
            return {"obligation": obligation, "classification": "missing measurement",
                    "action_seconds": None, "completion_seconds": None,
                    "bar_seconds": LATENCY_BAR, "fleet_alarm": fleet_alarm}
        elapsed = round(marks["action"]["at"] - marks["birth"]["at"], 6)
        done = marks.get("complete")
        completion = round(done["at"] - marks["birth"]["at"], 6) if done else None
        if elapsed < 0 or (done and done["at"] < marks["birth"]["at"]):
            return {"obligation": obligation, "classification": "missing measurement",
                    "action_seconds": None, "completion_seconds": None,
                    "bar_seconds": LATENCY_BAR, "fleet_alarm": fleet_alarm}
        passed = (elapsed <= LATENCY_BAR and not fleet_alarm
                  and marks["action"].get("actor") in set(authorized))
        return {"obligation": obligation, "classification": "pass" if passed else "late",
                "action_seconds": elapsed, "completion_seconds": completion,
                "bar_seconds": LATENCY_BAR, "fleet_alarm": fleet_alarm}


CONTRACT = digest(b"Delivery slice 1 harmless rehearsal v1")
ACCOUNTS = {
    "marin": (101, "PWA and GitHub, no SSH", []),
    "mei": (102, "PWA and GitHub, no SSH", []),
    "morgiana": (103, "PWA, GitHub and SSH", []),
    "muse": (104, "coordinator with GitHub", ["lead"]),
    "maki": (105, "deputy with GitHub and SSH", ["deputy"]),
    "approver": (106, "authorized approver", ["approver"]),
    "operator": (107, "operations", ["override"]),
}
CONFIG = {
    "repo": "fixture/delivery", "branch": "delivery-data", "repo_id": 99,
    "scanners": {"vm": 110, "laptop": 111},
    "roles": {name: {"id": number, "permissions": permissions}
              for name, (number, _, permissions) in ACCOUNTS.items()},
}


def verify(result, detail):
    if not result:
        raise AssertionError(detail)


class Fixture:
    """Isolated sources, write-once commits, and a separate receiving inbox."""

    def __init__(self):
        self.at = when(START)
        self.minutes = 0
        self.simulated_seconds = 0.0
        self.files = {f"{ROOT}/index.json": blank_index()}
        self.issue_list = {}
        self.ref = "0" * 40
        self.commits = []
        self.payloads = {"replacement.txt": b"Harmless replacement.\r\n",
                         "progress.txt": b"Read the harmless instructions.",
                         "approval.txt": b"Harmless note operation approval reference."}
        self.trace = []
        self.wakes = []
        self.actions = []
        self.outside = {}
        self.next_id = 1000
        self.bot = None
        self.conflict = False

    def minute(self, minutes):
        if minutes > self.minutes:
            self.simulated_seconds += (minutes - self.minutes) * 60
            self.minutes = minutes
        self.at = when(add(START, minutes))

    def monotonic(self):
        return self.simulated_seconds

    def now(self):
        return self.at

    def budget(self):
        return 30

    def verify(self, bot):
        self.bot = bot

    def head(self):
        return self.ref

    def snapshot(self, head):
        verify(head == self.ref, "fixture read must use the observed head")
        manifest = self.files[f"{ROOT}/index.json"]
        return self.ref, copy.deepcopy(manifest), {
            key: copy.deepcopy(self.files[f"{ROOT}/{key}/state.json"]) for key in manifest["tickets"]
        }

    def commit(self, head, tree, files, *, before=None):
        if head != self.ref or self.conflict:
            self.conflict = False
            raise Race("fixture lost a fast-forward race")
        verify(tree == head, "write uses the tree of its single parent")
        if before is not None and self.now() >= before:
            raise Race("report deadline elapsed before ledger write")
        self.files.update(copy.deepcopy(files))
        new = digest((head + dump(files)).encode())[:40]
        self.commits.append({"parent": head, "head": new, "paths": sorted(files), "at": iso(self.at)})
        self.ref = new
        return new

    def issues(self):
        return [self.issue(number) for number in self.issue_list]

    def issue(self, number):
        item = self.issue_list[number]
        return {"number": number, "body": item["open"]["body"], "state": item["state"],
                "closed_at": item.get("closed_at"), "comments": len(item["comments"])}

    def opened(self, issue):
        return copy.deepcopy(self.issue_list[issue["number"]]["open"])

    def comments(self, number):
        return copy.deepcopy(self.issue_list[number]["comments"])

    def edited(self, source):
        return source.get("edited", False)

    def payload(self, sha, path):
        verify(sha == SHA, "file read took a mutable reference")
        return self.payloads[path]

    def mention(self, principal):
        return "@fixture-" + str(principal)

    def comment(self, number, body):
        return self.post(number, self.bot, body)

    def reopen(self, number):
        self.issue_list[number]["state"] = "open"

    def post(self, number, principal, body):
        self.next_id += 1
        source = {"id": self.next_id, "body": body, "user": {"id": principal},
                  "created_at": iso(self.at), "updated_at": iso(self.at)}
        self.issue_list[number]["comments"].append(source)
        return source

    def publish(self, number, event):
        actor = ACCOUNTS[event["from"]][0]
        self.actions.append({"surface": "GitHub fixture", "actor": event["from"],
                             "operation": "post issue comment", "event": event["event_id"],
                             "at": iso(self.at)})
        return self.post(number, actor, dump(event))

    def open(self, number, event):
        source = {"id": f"issue-{number}", "body": MARKER + "\n\n```json\n" + dump(event) + "\n```",
                  "user": {"id": ACCOUNTS[event["from"]][0]}, "created_at": iso(self.at),
                  "updated_at": None, "issue_body": True}
        self.issue_list[number] = {"open": source, "comments": [], "state": "open"}

    def wake(self, route, alert):
        self.wakes.append({"alert": copy.deepcopy(alert), "route": route,
                           "send_at": iso(self.at), "transport_accepted": True})
        return False

    def pass_scan(self, instance="vm", **kwargs):
        answer = Scan(CONFIG, self, instance, instance + "-fixture-boot", wake=self.wake).run(**kwargs)
        self.trace.append(answer)
        return answer

    def view(self, actor, surface, target, outcome):
        self.actions.append({"actor": actor, "surface": surface, "operation": target,
                             "outcome": outcome, "at": iso(self.at)})

    def read_ticket(self, task):
        return self.files[f"{ROOT}/{task}/1/state.json"]

    def read_call(self, actor, issue):
        calls = [item for item in self.wakes if item["route"] == "oncall"
                 and item["alert"].get("issue") == issue and item["alert"]["recipient"] == actor]
        verify(len(calls) == 1, "expected one wake in the deputy inbox")
        self.view(actor, "independent oncall fixture", "read the escalation", calls[0]["alert"]["wake_id"])
        return calls[0]

    def read_replacement(self, actor, issue, decision):
        replies = [source for source in self.comments(issue)
                   if source["user"]["id"] == ACCOUNTS[decision["from"]][0]
                   and source["body"] == dump(decision)]
        verify(len(replies) == 1 and decision["next_holder"] == actor,
               "fixture recipient could not re-read the expected instruction")
        content = self.payload(SHA, decision["input"].split("/")[-1])
        verify(content == b"Harmless replacement.\r\n", "fixture input could not be read")
        self.view(actor, "GitHub fixture", "read issue reply and pinned artifact",
                  digest(content))


def message(task, role, seq, kind, to, **fields):
    return {"schema": 1, "task": task, "attempt": 1, "contract": CONTRACT, "from": role,
            "event_id": f"{task}/1/{role}/{seq}", "type": kind, "to": to, **fields}


def opening(task, worker, now):
    return message(task, "muse", 1, "OPEN", worker, worker=worker, lead="muse", deputy="maki",
                   grader="none", trace=f"trace-{task}", policy="normal", ask="Read the test review.",
                   input="Follow the test attachment instructions.", check_by=add(now, 10),
                   report_by=add(now, 30), payload="Hand off the harmless review.")


def decision(task, seq, target, source, dest, action, now, **fields):
    instruction = "Open the pinned replacement and report its first sentence."
    if action == "route_approval":
        instruction = "Review the harmless note operation in the authorized rehearsal session."
    return message(task, "maki", seq, "DECIDE", dest, reply_to=target, holder="maki", epoch=2,
                   action=action, next_holder=dest, body_sha256=source["body_sha256"],
                   instruction=instruction, pickup_by=add(now, 5), payload=instruction, **fields)


def pickup(task, role, seq, to, reply, event, text, **fields):
    return message(task, role, seq, "PICKUP", to, reply_to=reply,
                   decision_sha256=event["body_sha256"], observed=text, payload=text, **fields)


def run_case(case, output, entry_command):
    started = time.monotonic()
    start_utc = iso(datetime.now(timezone.utc))
    fixture = Fixture()
    fi = fixture
    observer = LatencyObserver(clock=fi.monotonic)
    worker = {"F01": "marin", "F02": "mei", "F03": "morgiana"}[case]
    file_ref = CONFIG["repo"] + "@" + SHA + "/"
    fi.pass_scan()
    fi.pass_scan("laptop")
    fi.open(1, opening(case, worker, START))
    verify(fi.pass_scan(dispatch=f"{case}/1")["dispatch"], "first dispatch needs an observed receipt")

    fi.minute(1)
    seed = iso(fi.at)
    report_id = None
    if case == "F01":
        fi.view(worker, "PWA fixture", "open original attachment", "access denied")
        blocker = message(case, worker, 1, "BLOCKED", "muse", needs="file",
                          payload="Access denied.\nNeed a readable copy. ")
        fi.publish(1, blocker)
        observer.birth(blocker["event_id"], wall=iso(fi.now()))
        report_id = blocker["event_id"]
        fi.pass_scan()
        deadline_minute = 6
    elif case == "F02":
        fi.view(worker, "PWA fixture", "open original attachment", "access denied")
        fi.outside["chat:fixture/mei/1"] = "Access denied opening the test attachment."
        fi.view(worker, "side chat fixture", "post only in side chat", "chat:fixture/mei/1")
        deadline_minute = 10
    else:
        progress = message(case, worker, 1, "PROGRESS", "muse", milestone="started note review",
                           evidence_ref=file_ref + "progress.txt", await_ui=True,
                           payload="At the step that may request approval.")
        fi.publish(1, progress)
        fi.pass_scan()
        fi.outside["fixture-note-card"] = {"operation": "review a harmless note", "state": "pending"}
        fi.view(worker, "PWA session fixture", "request harmless note review", "approval card shown")
        deadline_minute = 6

    fi.minute(deadline_minute - 1)
    fi.pass_scan("laptop")
    other = case + "-followup"
    fi.open(2, opening(other, worker, iso(fi.at)))
    fi.pass_scan()
    verify(not any(item["route"] == "oncall" for item in fi.wakes), "escalated before deadline")
    if case != "F01":
        verify(not any(source["user"]["id"] == ACCOUNTS[worker][0]
                       and '"type": "BLOCKED"' in source["body"] for source in fi.comments(1)),
               "fixture received a blocker on the primary channel")
    fi.minute(deadline_minute)
    deadline = iso(fi.at)
    before = copy.deepcopy(fi.comments(1))
    denied = fi.pass_scan("laptop", dispatch=f"{other}/1")
    verify(denied["gate_error"] == "dispatch HOLD", "dispatch did not enforce the affected worker HOLD")
    opened = fi.read_ticket(case)
    target, obligation = next(iter(opened["jobs"].items()))
    if report_id:
        verify(target == report_id, "escalation lost the original report ID")
    else:
        verify(opened["events"][target]["message"]["payload"] == "blocked_unknown",
               "silence alone must not identify a card")
    verify(obligation["epoch"] == 2 and obligation["holder"] == "maki"
           and obligation["missed"] == deadline, "transfer failed to establish deputy authority")
    obligation_id = target
    authorized = {obligation["holder"], opened["open"]["deputy"]}
    if case != "F01":
        observer.birth(obligation_id, wall=iso(fi.now()))
    detected = next(note["at"] for note in opened["notices"].values() if note["kind"] == "HOLD")
    call = fi.read_call("maki", 1)
    escalation = call["send_at"]
    fi.minute(deadline_minute + 1)
    picked_up = iso(fi.at)
    fi.publish(1, pickup(case, "maki", 1, "muse", target, opened["events"][target],
                         "Read the handoff and started the investigation."))
    fi.pass_scan()
    observer.action(obligation_id, "maki", wall=iso(fi.now()))
    deputy_seq = 2

    if case == "F02":
        source = "chat:fixture/mei/1"
        fi.view("maki", "side chat fixture", "read the original response", source)
        proxy = message(case, "maki", deputy_seq, "PROXY", worker, source=source, needs="file",
                        reply_to=target, payload=fi.outside[source])
        fi.publish(1, proxy)
        fi.pass_scan()
        target = proxy["event_id"]
        deputy_seq += 1
    if case == "F03":
        card = fi.outside["fixture-note-card"]
        verify(card["state"] == "pending", "deputy could not find the card in the session fixture")
        fi.view("maki", "authorized PWA session fixture", "inspect the worker session", card["operation"])
        route = decision(case, deputy_seq, target, fi.read_ticket(case)["events"][target],
                         "approver", "route_approval", iso(fi.at), evidence_ref=file_ref + "approval.txt",
                         observation="approval_observed", approval_scope="Harmless note review.")
        fi.publish(1, route)
        fi.pass_scan()
        fi.view("approver", "approval session fixture", "allow the harmless note review", card["operation"])
        fi.actions[-1]["effect_count"] = 1
        approved = pickup(case, "approver", 1, "maki", route["event_id"],
                          fi.read_ticket(case)["events"][route["event_id"]],
                          "Authorized the harmless note review in the fixture.")
        fi.publish(1, approved)
        fi.pass_scan()
        target = approved["event_id"]
        deputy_seq += 1

    fi.minute(deadline_minute + 2)
    next_step = decision(case, deputy_seq, target, fi.read_ticket(case)["events"][target],
                         worker, "provide_input", iso(fi.at), input=file_ref + "replacement.txt")
    fi.publish(1, next_step)
    fi.pass_scan()
    verify(fi.read_ticket(case)["jobs"][target]["phase"] == "pickup", "decision did not open pickup")
    fi.minute(deadline_minute + 3)
    fi.read_replacement(worker, 1, next_step)
    resume = pickup(case, worker, 1 if case == "F02" else 2, "maki", next_step["event_id"],
                    fi.read_ticket(case)["events"][next_step["event_id"]],
                    "Opened the pinned replacement and read its first sentence.",
                    next_check_by=add(iso(fi.at), 10), report_by=add(iso(fi.at), 30))
    fi.publish(1, resume)
    recovered = fi.pass_scan("laptop", dispatch=f"{other}/1")
    observer.complete(obligation_id, wall=iso(fi.now()))
    verify(recovered["dispatch"], "HOLD did not clear after receiver verified the replacement")
    resolved = iso(fi.at)
    verify(not fi.read_ticket(case)["jobs"] and not fi.read_ticket(case)["closed"],
           "resolution must return the worker to work")
    verify(when(detected) <= when(add(deadline, 5)) and when(escalation) <= when(add(deadline, 5))
           and when(picked_up) <= when(add(deadline, 5)), "fixture crossed the deadline budget")

    receipts = {path: data for path, data in fi.files.items() if "/events/" in path}
    for event in receipts.values():
        text = event["message"]["payload"].encode()
        verify(event["body_sha256"] == digest(text) and event["size"] == len(text),
               "receipt did not bind the original bytes")
    reflections = [source["body"] for issue in fi.issues() for source in fi.comments(issue["number"])
                   if source["user"]["id"] in CONFIG["scanners"].values()]
    observed = {
        "seed": seed, "deadline": deadline, "detection": detected, "escalation": escalation,
        "pickup": picked_up, "resolution": resolved, "fixture_minutes": [deadline_minute, deadline_minute + 3],
        "pre_deadline_sources": before, "scope": {"issues": [1, 2], "all_fixture_comments": True},
        "next_holder": worker, "gate_before": denied, "gate_after": recovered,
        "actions": fi.actions, "wakes": fi.wakes, "scans": fi.trace, "commits": fi.commits,
        "approval_fixture_effects": sum(action.get("effect_count", 0) for action in fi.actions),
        "worker_receipt": resume["event_id"],
    }
    alarm = any(item["alert"]["kind"] == "SCANNER_INCIDENT" for item in fi.wakes)
    latency = observer.classify(obligation_id, authorized, fleet_alarm=alarm)
    verdict = "PASS" if latency["classification"] == "pass" else "FAIL"
    result = {"case_id": case, "task": case, "attempt": 1, "worker": worker,
              "account_type": ACCOUNTS[worker][1], "contract_hash": CONTRACT,
              "config_sha256": digest(dump(CONFIG).encode()), "run": {
                  "started_utc": start_utc, "wall_seconds": round(time.monotonic() - started, 6),
                  "source_sha256": {p.name: digest(p.read_bytes()) for p in sorted(Path(__file__).parent.glob("*.py"))}},
              "claim": "Scripted local state, deadline, escalation and recipient readback follow the case.",
              "command": entry_command,
              "expected": "Hold at the modeled deadline and clear after a matching decision and pickup.",
              "actual": observed, "latency": latency, "verdict": verdict,
              "live_ui_and_latency": "BLOCKED"}
    folder = output / case
    folder.mkdir(parents=True, exist_ok=False)
    for name, artifact in (("result", result), ("hash-receipts", receipts), ("reflected", reflections)):
        (folder / (name + ".json")).write_text(dump(artifact) + "\n", encoding="utf-8")
    print(f"{case} {verdict} dry-run. Modeled D={deadline}, detection={detected}, "
          f"resolution={resolved}, latency={latency['action_seconds']}. Live BLOCKED.")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--case", choices=["F01", "F02", "F03"], action="append")
    args = parser.parse_args()
    cases = args.case or ["F01", "F02", "F03"]
    passed = failed = 0
    for case in cases:
        try:
            result = run_case(case, args.output, [Path(sys.executable).name, "-B", *sys.argv])
        except (AssertionError, OSError, KeyError, ValueError) as error:
            print(f"{case} FAIL dry-run: {error}", file=sys.stderr)
            failed += 1
            continue
        if result["verdict"] == "PASS":
            passed += 1
        else:
            failed += 1
    print(f"{passed} passed, {failed} failed. Fixture time is simulated.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
