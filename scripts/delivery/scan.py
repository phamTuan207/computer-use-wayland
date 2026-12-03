#!/usr/bin/env python3
"""Read GitHub, reconcile the delivery ledger, and check dispatch."""

import argparse
import copy
import fcntl
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from core import (Gap, IDENT, MARKER, REPORTS, ROOT, Rejected, active_override, add, clock,
                  digest, dump, held, intake, iso, matches, notice, parse, record,
                  reference, require, ticket_key, when)
from github import GitHub, Race, Unavailable, boot_id
from maestro import Maestro

SCANNERS = ("vm", "laptop")
RETRY_AFTER = (0, 2, 7, 17)
WAKE_KINDS = {"ACTION", "TRANSFER", "INCIDENT", "SENSOR"}
REPO_ROOT = Path(__file__).resolve().parents[2]


def write_local(path, value):
    pending = path.with_suffix(".tmp")
    pending.write_text(dump(value) + "\n", encoding="utf-8")
    pending.replace(path)


def scan_bytes(data, budget):
    require(len(data) <= 1_000_000, "payload exceeds the one-megabyte intake limit")
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        raise Rejected("payload format cannot be checked for personal data") from None
    require(b"\x00" not in data, "payload format cannot be checked for personal data")
    with TemporaryDirectory(prefix="delivery-screen-") as directory:
        screened = Path(directory) / "event.txt"
        screened.write_bytes(data)
        checks = [
            [sys.executable, "-B", str(REPO_ROOT / "rung3-ci/pii-scan.py"), str(screened)],
            ["gitleaks", "dir", str(directory), "--no-banner", "--redact", "--exit-code", "42"],
        ]
        config = REPO_ROOT / ".gitleaks.toml"
        if config.is_file():
            checks[1] += ["--config", str(config)]
        for command, found in zip(checks, (1, 42), strict=True):
            result = subprocess.run(command, capture_output=True, timeout=budget(), check=False)
            if result.returncode == found:
                raise Rejected("payload rejected by the privacy or secret check")
            if result.returncode:
                raise Unavailable("privacy or secret check unavailable")


def config_at(path):
    config = json.loads(Path(path).read_text(encoding="utf-8"))
    require(matches(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", config.get("repo"))
            and type(config["repo_id"]) is int and config["repo_id"] > 0
            and matches(r"[A-Za-z0-9_-]+", config.get("branch"))
            and config["branch"] not in {"main", "master"}, "invalid repository or data branch")
    roles = config["roles"]
    require(isinstance(roles, dict) and roles, "role table is required")
    ids = []
    for key, role in roles.items():
        require(matches(IDENT, key) and type(role["id"]) is int and role["id"] > 0
                and isinstance(role["permissions"], list)
                and all(item in {"lead", "deputy", "approver", "grader", "override"}
                        for item in role["permissions"]), "invalid role table entry")
        ids.append(role["id"])
    bots = config["scanners"]
    require(set(bots) == set(SCANNERS)
            and all(type(actor) is int and actor > 0 for actor in bots.values()),
            "configure both authenticated scanners")
    ids.extend(bots.values())
    require(len(set(ids)) == len(ids), "shared principals need verified session bindings")
    for name in ("wake", "oncall"):
        command = config[name]
        require(isinstance(command, list) and command and all(isinstance(x, str) and x for x in command)
                and Path(command[0]).is_absolute(), "configure local wake and independent oncall commands")
    require(config["wake"] != config["oncall"], "wake and oncall commands must be independent")
    return config


def blank_index():
    return {"schema": 1, "tickets": [], "sources": {}, "outbox": {},
            "health": {}, "observations": {}, "started_at": None}


def stale_scanners(index, now):
    stale = []
    for instance in SCANNERS:
        health = index["health"].get(instance, {})
        current = health.get("current")
        if (not current or current["coverage"] != "full"
                or not when(current["scan_finished"]) <= now <= when(add(current["scan_finished"], 10))):
            stale.append(instance)
    return stale


def fleet_ready(index, tickets, now):
    return not stale_scanners(index, now) or any(
        active_override(ticket, now, "fleet") for ticket in tickets.values()
    )


def receipt_marker(effect_id):
    return f"<!-- delivery-ref:{digest(effect_id.encode())} -->"


def path_for(key, event_id):
    return f"{ROOT}/{key}/events/{digest(event_id.encode())}.json"


def open_body(source):
    body = source["body"]
    found = re.search(r"(?m)^```json\r?\n(.*?)^\x60\x60\x60\s*$", body, re.DOTALL | re.MULTILINE)
    return found[1] if found else body.removeprefix(MARKER).strip()


class Scan:
    def __init__(self, config, remote, instance, boot, check=scan_bytes, wake=None):
        self.config = config
        self.remote = remote
        self.instance = instance
        self.boot = boot
        self.roles = config["roles"]
        self.bots = set(config["scanners"].values())
        self.check = check
        self.wake = wake or self.call_wake
        self.maestro = Maestro(config, remote.budget)
        self.coverage = {}
        self.head = None
        self.finished = None
        self.phase = "verify"
        self.present_obligations = []
        self.missing_reports = []

    def load(self):
        self.head = self.remote.head()
        self.tree, self.index, self.tickets = self.remote.snapshot(self.head)
        if self.index.get("schema") != 1:
            raise Unavailable("unsupported ledger index")
        self.previous_index = copy.deepcopy(self.index)
        self.previous_tickets = copy.deepcopy(self.tickets)
        self.approval_deadline = None

    def guard_approval(self, deadline):
        self.approval_deadline = min(self.approval_deadline or deadline, deadline)

    def save(self):
        self.index["tickets"] = sorted(self.tickets)
        files = {}
        if self.index != self.previous_index:
            files[f"{ROOT}/index.json"] = self.index
        for key, ticket in self.tickets.items():
            old = self.previous_tickets.get(key, {})
            if old == ticket:
                continue
            files[f"{ROOT}/{key}/state.json"] = ticket
            for event_id, saved in ticket["events"].items():
                if event_id not in old.get("events", {}):
                    files[path_for(key, event_id)] = saved
            if ticket["maestro"] and ticket["maestro"] != old.get("maestro"):
                files[f"{ROOT}/{key}/maestro.json"] = ticket["maestro"]
        if files:
            if self.approval_deadline is not None and self.remote.now() >= self.approval_deadline:
                raise Race("report deadline elapsed before ledger write")
            self.remote.commit(self.head, self.tree, files, before=self.approval_deadline)
            self.load()
        elif self.remote.head() != self.head:
            raise Race("ledger changed during the scan")

    def enqueue(self, effect_id, **effect):
        self.index["outbox"].setdefault(effect_id, {"status": "pending", **effect})

    def receipt(self, origin, issue, text, key=None, record_path=None):
        self.enqueue(origin, kind="comment", issue=issue, text=text, ticket=key,
                     record_path=record_path)
        self.index["sources"][origin] = True

    def pinned(self, text):
        return reference(text, self.config["repo"])

    def validate_content(self, msg):
        self.check("\n".join(str(value) for value in msg.values()).encode(), self.remote.budget)
        references = {msg[key] for key in ("evidence_ref", "file") if key in msg}
        if "input" in msg and (msg["type"] == "DECIDE" or "@" in msg["input"]):
            references.add(msg["input"])
        files = {ref: self.remote.payload(*self.pinned(ref)) for ref in sorted(references)}
        data = msg["payload"].encode()
        if "file" in msg:
            data = files[msg["file"]]
            self.check(data, self.remote.budget)
        if "body_sha256" in msg and msg["type"] == "RESULT":
            require(msg["body_sha256"] == digest(data), "provided hash differs from payload")
        evidence_sha = digest(files[msg["evidence_ref"]]) if "evidence_ref" in msg else None
        return data, evidence_sha

    def process_source(self, issue, source):
        origin = f'{issue}/{source["id"]}'
        principal = (source.get("user") or {}).get("id")
        if origin in self.index["sources"] or principal in self.bots:
            return
        body = source["body"] or ""
        is_open = source.get("issue_body", False)
        if not is_open and not body.lstrip().startswith(("{", "```json")):
            return
        now = self.remote.now()
        key = None
        authenticated = False
        try:
            msg = parse(open_body(source) if is_open else body.replace("\r\n", "\n"))
            if is_open:
                require(msg["type"] == "OPEN", "issue body must contain OPEN")
            key = ticket_key(msg)
            role = self.roles.get(msg["from"], {})
            require(role.get("id") == principal and role
                    and msg["to"] in self.roles, "sender or destination is not authorized by the role table")
            authenticated = True
            created = when(source["created_at"])
            require((not source["updated_at"] if is_open else source["updated_at"] == source["created_at"]
                     and not self.remote.edited(source)),
                    "edited before intake, post a fresh event")
            require(created <= now, "clock_unknown: event appears in the future")
            clock(self.tickets, created, observed=now)
            data, evidence_sha = self.validate_content(msg)
            now = self.remote.now()
            saved = record(msg, data, source, now)
            if evidence_sha:
                saved["evidence_sha256"] = evidence_sha
            if msg["type"] == "OPEN" and key not in self.tickets:
                if not self.can_assign(msg["worker"], now):
                    self.enqueue(origin + "/deferred", kind="comment", issue=issue, ticket=None,
                                 text="DEFERRED: dispatch HOLD. Wait for a fresh receipt.")
                    return
                require(when(msg["check_by"]) > now, "OPEN check deadline elapsed before acceptance")
            candidate = copy.deepcopy(self.tickets.get(key))
            actual = intake(self.tickets, msg, saved, issue, self.roles, created,
                            fleet_ready(self.index, self.tickets, now),
                            lambda event: self.maestro.open(event, created),
                            lambda ticket: not ticket["maestro"] or ticket["maestro"]["state"] == "ship",
                            guard_approval=self.guard_approval)
            ticket = self.tickets[key]
            if actual is saved:
                try:
                    if "conflicts_with" not in actual:
                        self.maestro.advance(ticket, msg, created)
                except (Rejected, Unavailable):
                    if candidate is None:
                        del self.tickets[key]
                    else:
                        self.tickets[key] = candidate
                    raise
            event = next(event for event, entry in ticket["events"].items() if entry is actual)
            label = "HOLD (conflict)" if "conflicts_with" in actual else "ACCEPTED"
            text = f'{label} `{msg["event_id"]}`, SHA-256 `{actual["body_sha256"]}`.'
            self.receipt(origin, issue, text, key=key, record_path=path_for(key, event))
            ticket.get("gaps", {}).pop(origin, None)
        except Gap as error:
            if key in self.tickets and self.tickets[key]["issue"] == issue:
                self.tickets[key].setdefault("gaps", {})[origin] = str(error)
            self.enqueue(origin + "/gap", kind="comment", issue=issue, ticket=None,
                         text=f"DEFERRED: {error}. Replay the missing event.")
        except Rejected as error:
            self.receipt(origin, issue, f"REJECTED: {error}.")
            ticket = self.tickets.get(key)
            if (authenticated and ticket and ticket["issue"] == issue
                    and msg["contract"] == ticket["open"]["contract"]
                    and msg["from"] in {ticket["open"][role] for role in ("worker", "lead", "deputy")}
                    and msg["type"] != "OPEN"):
                actor = msg["from"]
                seq = int(msg["event_id"].rsplit("/", 1)[1])
                if seq == ticket["seq"].get(actor, 0) + 1:
                    ticket["seq"][actor] = seq
                ticket.get("gaps", {}).pop(origin, None)

    def read_sources(self):
        issues = {item["number"]: item for item in self.remote.issues()
                  if "pull_request" not in item
                  and (MARKER in (item.get("body") or ""))}
        for ticket in self.tickets.values():
            number = ticket["issue"]
            if number not in issues:
                issues[number] = self.remote.issue(number)
        sources = []
        reflected = {}
        for number, issue in sorted(issues.items()):
            comments = self.remote.comments(number)
            if issue.get("comments", len(comments)) != len(comments):
                raise Unavailable("issue comment listing changed during pagination")
            reflected[number] = {comment["body"] for comment in comments
                                 if (comment.get("user") or {}).get("id") in self.bots}
            sources.extend((number, comment) for comment in comments)
            origin = f"{number}/issue-{number}"
            if origin not in self.index["sources"] and MARKER in (issue.get("body") or ""):
                sources.append((number, self.remote.opened(issue)))
        self.coverage = {"issues": len(issues), "comments": sum(not source.get("issue_body", False)
                                                                for _, source in sources)}
        return issues, sorted(sources, key=lambda pair: (when(pair[1]["created_at"]),
                                                         not pair[1].get("issue_body", False),
                                                         pair[1]["id"])), reflected

    def prepare(self, signal):
        self.phase = "read"
        issues, sources, reflected = self.read_sources()
        pre_notices = {key: set(ticket.get("notices", {}))
                       for key, ticket in self.tickets.items()}
        pre_outbox = set(self.index["outbox"])
        self.phase = "intake"
        for number, source in sources:
            self.process_source(number, source)
        now = self.remote.now()
        clock(self.tickets, now)
        if signal:
            ticket = self.tickets.get(signal["ticket"])
            require(ticket and not ticket["closed"], "sensor signal needs an active ticket")
            target = ticket["open"]["event_id"]
            notice(ticket, target, "SENSOR", ticket["open"]["lead"], now, iso(now),
                   signal["source"])
            notice_id = f'{target}/SENSOR/{ticket["open"]["lead"]}'
            previous = ticket["notices"].pop(notice_id)
            ticket["notices"].setdefault(f'{notice_id}/{signal["source"]}', previous)
        self.enqueue_notices(issues)
        self.present_obligations, self.missing_reports = self.reconcile(
            now, pre_notices, pre_outbox)
        self.enqueue_notices(issues)
        self.health_alerts(now)
        self.reconcile_comments(reflected, now)
        self.save()

    def enqueue_notices(self, issues):
        for key, ticket in self.tickets.items():
            issue = ticket["issue"]
            if issues[issue]["state"] == "closed" and (not ticket["closed"] or ticket["jobs"]):
                self.enqueue(f'{key}/reopen/{issues[issue]["closed_at"]}', kind="reopen",
                             ticket=key, issue=issue)
            for event_id, alert in ticket["notices"].items():
                effect = f"{key}/{event_id}"
                kind = alert["kind"]
                target = alert["recipient"]
                if effect + "/comment" not in self.index["outbox"]:
                    mention = (self.remote.mention(self.roles[target]["id"])
                               if target in self.roles else "")
                    text = (f'{mention} {kind} `{key}`, event `{alert["target"]}`, '
                            f'{alert["detail"]}. Due `{alert["due"]}`.').strip()
                    self.enqueue(effect + "/comment", kind="comment", ticket=key, issue=issue,
                                 text=text, obligation=alert["target"], handler=target)
                if kind in WAKE_KINDS:
                    wake = self.index["outbox"].get(effect + "/wake")
                    if wake is None:
                        wake_alert = {"wake_id": effect, "ticket": key, "issue": issue, **alert}
                        saved = ticket["events"][wake_alert["target"]]
                        wake_alert["body_sha256"] = saved["body_sha256"]
                        wake_alert["source_id"] = saved["source_id"]
                        wake_alert["contract"] = ticket["open"]["contract"]
                        wake_alert["trace"] = ticket["open"]["trace"]
                        self.enqueue(effect + "/wake", kind="wake", ticket=key, wake=wake_alert,
                                     obligation=alert["target"], handler=target,
                                     route="oncall" if kind in {"TRANSFER", "INCIDENT"} else "wake",
                                     tries=[], **({"status": "settled"}
                                                  if alert.get("resolved_by") else {}))
                    elif alert.get("resolved_by") and wake["status"] != "observed":
                        wake.update(status="settled", resolved_by=alert["resolved_by"])

    def report_handler(self, ticket, worker):
        holder = ticket["open"]["lead"]
        if any(job.get("late_holder") == worker and job["missed"]
               for job in ticket["jobs"].values()):
            holder = ticket["open"]["deputy"]
        return holder

    def notice_handler(self, ticket, obligation):
        for alert in ticket.get("notices", {}).values():
            if alert["target"] == obligation:
                return alert["recipient"]
        return self.report_handler(ticket, ticket["open"]["worker"])

    def notice_gap(self, ticket, key, obligation, pre_notices, pre_outbox):
        known = pre_notices.get(key, set())
        for notice_key, alert in ticket.get("notices", {}).items():
            if alert["target"] != obligation or notice_key not in known:
                continue
            suffixes = ["comment"] + (["wake"] if alert["kind"] in WAKE_KINDS else [])
            if any(f"{key}/{notice_key}/{suffix}" not in pre_outbox for suffix in suffixes):
                return "notice"
        return None

    def reconcile(self, now, pre_notices=None, pre_outbox=None):
        if pre_notices is None:
            pre_notices = {key: set(ticket.get("notices", {}))
                           for key, ticket in self.tickets.items()}
        if pre_outbox is None:
            pre_outbox = set(self.index["outbox"])
        entries = {}

        def add(obligation, missing=None, handler=None, kind="open"):
            entry = entries.setdefault(obligation, {"present": None, "missing": None})
            if missing:
                if entry["missing"] is None:
                    entry["missing"] = {"obligation": obligation, "missing": missing,
                                        "handler": handler, "kind": kind}
            elif entry["present"] is None:
                entry["present"] = {"obligation": obligation, "kind": kind,
                                    "holder": handler}

        for key, ticket in sorted(self.tickets.items()):
            opened = ticket["open"]
            worker = opened["worker"]
            events = ticket["events"]
            jobs = ticket["jobs"]
            closed = ticket.get("closed_obligations", {})
            reported = any(
                saved["message"].get("type") in REPORTS
                or saved["message"].get("type") == "TIMEOUT"
                for saved in events.values())
            if not ticket["closed"] and ticket["work"] is not None:
                add(opened["event_id"], None, worker, "work")
            elif not ticket["closed"] and not jobs and not reported:
                add(opened["event_id"], "work", worker, "work")
            for obligation, saved in sorted(events.items()):
                if (saved["message"].get("type") not in REPORTS
                        and saved["message"].get("type") != "TIMEOUT"):
                    continue
                if obligation.endswith("/pickup-timeout"):
                    continue
                record = closed.get(obligation)
                job = jobs.get(obligation) or next(
                    (item for item in jobs.values() if item.get("original") == obligation), None)
                epoch = max(saved.get("obligation_epoch", 1), job["epoch"] if job else 1)
                if job is None:
                    if record and record.get("epoch", 0) >= epoch:
                        add(obligation, None, None, "closed")
                        continue
                    handler = self.report_handler(ticket, worker)
                    add(obligation, "evidence" if record else "job", handler, "report")
                    if not ticket["closed"]:
                        notice(ticket, obligation, "HOLD", handler, now, iso(now),
                               "expected record missing" if not record else "closing evidence is stale")
                    continue
                if record and record.get("epoch", 0) < epoch:
                    add(obligation, "evidence", job["holder"], "report")
                    if not ticket["closed"]:
                        notice(ticket, obligation, "HOLD", job["holder"], now, iso(now),
                               "closing evidence is stale")
                    continue
                if job["phase"] in {"decision", "deputy", "oncall"} and now >= when(job["due"]):
                    add(obligation, "decision", job["holder"], "report")
                    continue
                gap = self.notice_gap(ticket, key, obligation, pre_notices, pre_outbox)
                if gap:
                    add(obligation, gap, self.notice_handler(ticket, obligation), "report")
                    continue
                add(obligation, None, job["holder"], "report")
            for obligation, saved in sorted(events.items()):
                if saved["message"].get("type") != "DECIDE":
                    continue
                record = closed.get(obligation)
                job = next((item for item in jobs.values()
                            if item.get("decision") == obligation), None)
                epoch = max(saved.get("obligation_epoch", 1), job["epoch"] if job else 1)
                if job is not None:
                    add(obligation, None, job["holder"], "pickup")
                elif record and record.get("epoch", 0) >= epoch:
                    add(obligation, None, None, "closed")
                else:
                    add(obligation, "evidence" if record else "pickup",
                        saved["message"].get("next_holder"), "pickup")
        present = [entry["present"] for entry in entries.values()
                   if entry["present"] and not entry["missing"]]
        missing = [entry["missing"] for entry in entries.values() if entry["missing"]]
        return present, missing

    def effect_obligation(self, effect_id, item):
        if item.get("obligation"):
            return item["obligation"]
        ticket = self.tickets.get(item.get("ticket"))
        base = effect_id.rsplit("/", 1)[0]
        if ticket:
            for notice_key, alert in ticket.get("notices", {}).items():
                if f'{item["ticket"]}/{notice_key}' == base:
                    return alert["target"]
        wake = item.get("wake") or {}
        return wake.get("wake_id")

    def effect_handler(self, effect_id, item, obligation):
        if item.get("handler"):
            return item["handler"]
        ticket = self.tickets.get(item.get("ticket"))
        if ticket:
            base = effect_id.rsplit("/", 1)[0]
            for notice_key, alert in ticket.get("notices", {}).items():
                if alert["target"] == obligation and f'{item["ticket"]}/{notice_key}' == base:
                    return alert["recipient"]
            jobs = ticket["jobs"]
            job = jobs.get(obligation) or next(
                (entry for entry in jobs.values() if entry.get("original") == obligation), None)
            if job:
                return job["holder"]
            return self.report_handler(ticket, ticket["open"]["worker"])
        wake = item.get("wake") or {}
        return wake.get("recipient") or "oncall"

    def reconcile_delivery(self, now):
        missing = []
        seen = set()
        for effect_id, item in self.index["outbox"].items():
            if item["kind"] not in {"comment", "wake"}:
                continue
            if item["status"] == "ambiguous":
                kind = "delivery"
            elif (item["kind"] == "wake" and len(item.get("tries", ())) >= len(RETRY_AFTER)
                  and item["status"] not in {"observed", "settled"}):
                kind = "wake"
            else:
                continue
            obligation = self.effect_obligation(effect_id, item)
            if not obligation or obligation in seen:
                continue
            seen.add(obligation)
            missing.append({"obligation": obligation, "missing": kind,
                            "handler": self.effect_handler(effect_id, item, obligation),
                            "kind": item["kind"]})
        return missing

    def health_alerts(self, now):
        for item in self.index["outbox"].values():
            if (item["kind"] == "wake" and item["wake"]["kind"] in {"INCIDENT", "SCANNER_INCIDENT"}
                    and item["tries"] and item["status"] not in {"observed", "settled"}
                    and now >= when(add(item["tries"][0]["at"], 5))):
                item.setdefault("unclaimed_at", iso(now))
        for instance in stale_scanners(self.index, now):
            good = self.index["health"].get(instance, {}).get("good")
            since = good["scan_finished"] if good else self.index["started_at"]
            if since and now >= when(add(since, 10)):
                key = f"scanner/{instance}/{since}"
                self.enqueue(key, kind="wake", ticket=None, route="oncall", tries=[],
                             wake={"wake_id": key, "kind": "SCANNER_INCIDENT", "instance": instance,
                                   "recipient": "oncall", "at": iso(now), "due": add(since, 15),
                                   "detail": "complete GitHub scan heartbeat missing"})

    def reconcile_comments(self, reflected, now):
        for effect_id, item in self.index["outbox"].items():
            if item["kind"] != "comment" or item["issue"] not in reflected:
                continue
            if item["text"] + "\n\n" + receipt_marker(effect_id) in reflected.get(item["issue"], ()):
                if item["status"] != "observed":
                    item.update(status="observed", observed_at=iso(now))
            elif (item["status"] in {"claimed", "observed"} and item.get("claimed_at")
                  and now >= when(add(item["claimed_at"], 5))):
                item["status"] = "ambiguous"

    def call_wake(self, route, alert):
        # The adapter receives no credentials or report text.
        result = subprocess.run(self.config[route], input=dump(alert).encode(), capture_output=True,
                                timeout=min(15, self.remote.budget()), check=False)
        if result.returncode:
            return None
        try:
            reply = json.loads(result.stdout)
        except ValueError:
            return None
        if isinstance(reply, dict) and reply.get("wake_id") == alert["wake_id"] and reply.get("accepted") is True:
            return reply.get("received") is True
        return None

    # Comments are exactly-one: the receipt marker read-back settles each
    # comment effect once. Wakes are at-least-once: a crash after delivery
    # but before the outcome save leaves tries received=false, the claim
    # expires, and the retry sends the same wake_id again. Receivers must
    # dedup by wake_id and act once (see README adapter contract).
    def deliver(self):
        self.phase = "effects"
        claims = []
        now = self.remote.now()
        for key, item in self.index["outbox"].items():
            if item["kind"] == "wake" and any(
                    attempt.get("received") for attempt in item.get("tries", ())):
                if item["status"] not in {"observed", "settled"}:
                    item.update(status="observed", observed_at=iso(now))
                continue
            if (item["kind"] != "comment" and item["status"] == "claimed"
                    and now >= when(add(item["claimed_at"], 5))):
                item["status"] = "pending"
            if item["status"] != "pending":
                continue
            if item.get("record_path"):
                url = f'https://github.com/{self.config["repo"]}/blob/{self.head}/{item["record_path"]}'
                item["text"] += f" [Ledger record]({url})."
            if item["kind"] == "wake":
                tries = item["tries"]
                if len(tries) >= len(RETRY_AFTER):
                    continue
                if now < when(add(item["wake"]["at"], RETRY_AFTER[len(tries)])):
                    continue
                if tries and now < when(add(tries[-1]["at"], (2, 5, 10)[len(tries) - 1])):
                    continue
                tries.append({"at": iso(now), "accepted": False, "received": False})
            item.update(status="claimed", claimed_at=iso(now), claimed_by=self.instance)
            claims.append(key)
        if not claims:
            return
        self.save()
        outcomes = {}
        for effect_id in claims:
            item = self.index["outbox"][effect_id]
            kind = item["kind"]
            if kind == "comment":
                self.remote.comment(item["issue"], item["text"] + "\n\n" + receipt_marker(effect_id))
                outcomes[effect_id] = {"status": "claimed"}
            elif kind == "reopen":
                self.remote.reopen(item["issue"])
                outcomes[effect_id] = {"status": "observed"}
            else:
                accepted = self.wake(item["route"], item["wake"])
                tried = item["tries"]
                tried[-1].update(at=iso(self.remote.now()), accepted=accepted is not None,
                                 received=accepted is True)
                outcomes[effect_id] = {"status": "observed" if accepted is True else "pending",
                                       "tries": tried}
        reflected = {}
        for issue in sorted({self.index["outbox"][key]["issue"] for key in claims
                             if self.index["outbox"][key]["kind"] == "comment"}):
            reflected[issue] = {comment["body"] for comment in self.remote.comments(issue)
                                if (comment.get("user") or {}).get("id") in self.bots}
        for effect_id, fields in outcomes.items():
            self.index["outbox"][effect_id].update(fields)
        self.reconcile_comments(reflected, self.remote.now())
        for effect_id in claims:
            item = self.index["outbox"][effect_id]
            if item["kind"] == "comment" and item["status"] != "observed":
                item["status"] = "ambiguous"
        self.save()

    def heartbeat(self, error=None):
        now = self.remote.now()
        previous = self.index["health"].get(self.instance, {})
        current = previous.get("current", {})
        cycle = current.get("cycle", 0) + 1 if current.get("boot_id") == self.boot else 1
        jobs = [job["due"] for ticket in self.tickets.values() for job in ticket["jobs"].values()]
        jobs += [min(work["check_by"], work["report_by"]) for ticket in self.tickets.values()
                 if (work := ticket["work"])]
        waiting = sum(item["status"] not in {"observed", "settled"}
                      for item in self.index["outbox"].values())
        wakes = [attempt for item in self.index["outbox"].values() if item["kind"] == "wake"
                 for attempt in item["tries"]]
        counts = {**self.coverage, "wake_attempts": len(wakes),
                  "wake_received": sum(attempt["received"] for attempt in wakes),
                  "ambiguous": sum(item["status"] == "ambiguous"
                                   for item in self.index["outbox"].values())}
        beat = {"instance": self.instance, "boot_id": self.boot, "cycle": cycle,
                "scan_finished": iso(now), "remote_head": self.head,
                "coverage": "unknown" if error else "full", "backlog": waiting,
                "oldest_due": min(jobs, default=None), "last_error": error,
                "counts": counts}
        self.index["started_at"] = self.index["started_at"] or iso(now)
        self.index["health"][self.instance] = {"current": beat,
                                               "good": previous.get("good") if error else beat}
        self.observe_peer(now)
        self.finished = beat
        return beat

    def observe_peer(self, now):
        peer = "laptop" if self.instance == "vm" else "vm"
        current = self.index["health"].get(peer, {}).get("good")
        if not current or not when(current["scan_finished"]) <= now:
            return
        previous = self.index["observations"].get(self.instance, {})
        if current["boot_id"] == previous.get("boot_id") and current["cycle"] <= previous.get("cycle", 0):
            return
        if current["remote_head"] != previous.get("remote_head"):
            self.index["observations"][self.instance] = {
                "peer": peer, "boot_id": current["boot_id"], "cycle": current["cycle"],
                "remote_head": current["remote_head"], "observed_at": iso(now),
            }

    def can_assign(self, worker, now):
        if not fleet_ready(self.index, self.tickets, now) or held(self.tickets, worker, now):
            return False
        affected = set()
        for key, entry in self.tickets.items():
            if entry["open"]["worker"] != worker:
                continue
            if self.maestro.overdue(entry, now):
                return False
            if not active_override(entry, now, key):
                if entry.get("gaps"):
                    return False
                affected.add(key)
        return not any(item.get("ticket") in affected and item["kind"] != "wake"
                       and item["status"] in {"claimed", "ambiguous"}
                       for item in self.index["outbox"].values())

    def authorize(self, key, now):
        ticket = self.tickets.get(key)
        require(ticket and not ticket["closed"] and not ticket["dispatched"],
                "dispatch needs a new accepted OPEN")
        worker = ticket["open"]["worker"]
        require(self.can_assign(worker, now), "dispatch HOLD")
        opened = ticket["events"][ticket["open"]["event_id"]]
        effect = self.index["outbox"].get(f'{ticket["issue"]}/{opened["source_id"]}')
        require(effect and effect["status"] == "observed", "OPEN receipt has not been read back")
        ticket["dispatched"] = True
        return {"task": ticket["open"]["task"], "attempt": ticket["open"]["attempt"],
                "worker": worker, "issue": ticket["issue"], "contract": ticket["open"]["contract"]}

    def run(self, dispatch=None, signal=None):
        self.remote.verify(self.config["scanners"][self.instance])
        for _ in range(3):
            try:
                self.load()
                self.prepare(signal)
                self.deliver()
                self.phase = "heartbeat"
                self.remote.budget()
                latest = self.remote.now()
                gate_result, gate_error = None, None
                if dispatch:
                    try:
                        gate_result = self.authorize(dispatch, latest)
                    except Rejected as error:
                        gate_error = str(error)
                self.heartbeat()
                self.save()
                self.remote.budget()
                missing = {}
                for entry in self.missing_reports + self.reconcile_delivery(self.remote.now()):
                    missing.setdefault(entry["obligation"], entry)
                return {"heartbeat": self.finished, "dispatch": gate_result, "gate_error": gate_error,
                        "fleet_hold": not fleet_ready(self.index, self.tickets, self.remote.now()),
                        "stale_scanners": stale_scanners(self.index, self.remote.now()),
                        "missing_reports": list(missing.values()), "ledger_head": self.head}
            except Race:
                continue
        raise Unavailable("concurrent ledger updates exhausted retries")

    def failure(self, error):
        if self.remote.server_date and self.head and len(error.args) == 1:
            self.load()
            self.heartbeat(error=f"{self.phase}: {error.args[0]}")
            self.save()


def result_exit(answer):
    # Exit 3: scan completed but reconcile found missing obligations. Automation must alarm.
    if answer["gate_error"]:
        return 2
    if answer["missing_reports"]:
        return 3
    return 0


def command_run(args, config, state_file):
    boot = boot_id()
    state = json.loads(state_file.read_text(encoding="utf-8")) if state_file.exists() else {}
    now = datetime.now(timezone.utc)
    scanner = None
    error = None
    try:
        if state.get("retry_until") and now < when(state["retry_until"]):
            raise Unavailable("GitHub retry window has not elapsed")
        if args.command != "scan":
            require(matches(IDENT, args.task) and 1 <= args.attempt <= 999999, "invalid task or attempt")
        key = f"{args.task}/{args.attempt}" if args.command != "scan" else None
        signal = None
        if args.command == "signal":
            require(matches(r"(chat|file|log):[A-Za-z0-9_/-]{1,180}", args.source),
                    "sensor source must be a stable, non-sensitive ID")
            signal = {"ticket": key, "source": args.source}
        scanner = Scan(config, GitHub(config), args.instance, boot)
        answer = scanner.run(dispatch=key if args.command == "dispatch" else None, signal=signal)
        write_local(state_file, {"heartbeat": answer["heartbeat"]})
        print(dump(answer))
        return result_exit(answer)
    except (Unavailable, Rejected, ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as failure:
        error = failure
    if isinstance(error, Rejected):
        print(dump({"gate_error": str(error)}), file=sys.stderr)
        return 2
    reason = error.args[0] if isinstance(error, (Unavailable, Rejected)) else type(error).__name__
    previous = state.get("heartbeat", {})
    cycle = previous.get("cycle", 0) + 1 if previous.get("boot_id") == boot else 1
    heartbeat = {"instance": args.instance, "boot_id": boot, "cycle": cycle,
                 "coverage": "unknown", "scan_finished": iso(datetime.now(timezone.utc)),
                 "remote_head": scanner.head if scanner else None, "backlog": None,
                 "oldest_due": None, "last_error": reason}
    state["heartbeat"] = heartbeat
    if isinstance(error, Unavailable) and len(error.args) == 3:
        retry, reset = error.args[1:]
        state["retry_until"] = iso(datetime.fromtimestamp(
            max(int(reset or 0), datetime.now(timezone.utc).timestamp() + int(retry or 60)), timezone.utc))
    first_failure = state.setdefault("unknown_since", heartbeat["scan_finished"])
    alert = {"kind": "GITHUB_UNKNOWN", "instance": args.instance, "detail": reason,
             "wake_id": f"github-unknown/{args.instance}/{first_failure}",
             "recipient": "oncall", "at": heartbeat["scan_finished"], "due": add(first_failure, 5)}
    attempts = state.setdefault("oncall_attempts", [])
    if (not state.get("oncall_received") and len(attempts) < len(RETRY_AFTER)
            and (not attempts or now >= when(add(attempts[-1]["at"], (2, 5, 10)[len(attempts) - 1])))):
        result = {"accepted": False, "received": False}
        try:
            output = subprocess.run(config["oncall"], input=dump(alert).encode(),
                                    capture_output=True, timeout=15, check=False)
            if output.returncode == 0:
                ack = json.loads(output.stdout)
                if isinstance(ack, dict) and ack.get("wake_id") == alert["wake_id"]:
                    result = {key: ack.get(key) is True for key in result}
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        attempts.append({"at": iso(datetime.now(timezone.utc)), **result})
        state["oncall_received"] = result["accepted"] and result["received"]
    remote_written = False
    if scanner:
        try:
            scanner.failure(Unavailable(reason) if len(error.args) != 3 else error)
            remote_written = bool(scanner.finished and scanner.finished["coverage"] == "unknown")
        except (Unavailable, ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError):
            pass
    write_local(state_file, state)
    print(dump({"heartbeat": heartbeat, "fleet_hold": True, "heartbeat_written": remote_written,
                "retry_until": state.get("retry_until"), "oncall": attempts[-1] if attempts else None}),
          file=sys.stderr)
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--instance", required=True, choices=SCANNERS)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("scan", help="reconcile GitHub and write scanner heartbeat")
    dispatch = sub.add_parser("dispatch", help="reserve dispatch against the reconciled ledger")
    dispatch.add_argument("task")
    dispatch.add_argument("attempt", type=int)
    source = sub.add_parser("signal", help="record an existing sensor wake without altering deadlines")
    source.add_argument("task")
    source.add_argument("attempt", type=int)
    source.add_argument("source")
    args = parser.parse_args()
    try:
        config = config_at(args.config)
        state_dir = Path(args.config).resolve().parent / "state"
        state_dir.mkdir(mode=0o700, exist_ok=True)
        with (state_dir / (args.instance + ".lock")).open("a", encoding="ascii") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return command_run(args, config, state_dir / (args.instance + ".json"))
    except (ValueError, OSError, KeyError, TypeError) as error:
        reason = str(error) if isinstance(error, Rejected) else type(error).__name__
        print(dump({"instance": args.instance, "coverage": "unknown",
                    "last_error": reason, "fleet_hold": True}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
