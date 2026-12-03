"""Delivery protocol and deadline transitions. Transport supplies authenticated sources."""

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import PurePosixPath

ROOT = "coord/delivery"
MARKER = "<!-- fleet-delivery:v1 -->"
IDENT = r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}"
HASH = r"[0-9a-f]{64}"
BASE = "schema type task attempt event_id from to contract payload"
FIELDS = {
    "OPEN": ("trace worker lead deputy grader ask input check_by report_by policy", ""),
    "BLOCKED": ("needs", "evidence_ref source last_step"),
    "ERROR": ("needs", "evidence_ref source last_step"),
    "RESULT": ("evidence_ref", "file body_sha256"),
    "QUESTION": ("needs", "evidence_ref"),
    "PROGRESS": ("milestone evidence_ref", "await_ui"),
    "PROXY": ("source needs reply_to", ""),
    "DECIDE": ("reply_to body_sha256 holder epoch action next_holder instruction pickup_by",
               "input evidence_ref child observation approval_scope report_by reason"),
    "PICKUP": ("reply_to decision_sha256 observed", "next_check_by report_by"),
    "OVERRIDE": ("scope reason expires owner", ""),
    "GRADE_ACK": ("commit", ""),
    "GRADE_VERDICT": ("commit verdict diff_hash case_id evidence_hash", ""),
}
REPORTS = {"BLOCKED": 5, "ERROR": 5, "RESULT": 10, "QUESTION": 10}
ACTIONS = {"provide_input", "answer", "request_changes", "route_approval",
           "handoff", "complete", "stop", "resolve_conflict"}
EMPTY_ACK = {"seen", "ok", "ack", "received", "đã xem", "đã nhận"}


class Rejected(ValueError):
    pass


class Gap(Rejected):
    pass


def require(condition, reason):
    if not condition:
        raise Rejected(reason)


def dump(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def iso(value):
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def when(value):
    try:
        parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        require(iso(parsed) == value, "expected an ISO 8601 UTC timestamp")
        return parsed
    except (TypeError, ValueError):
        raise Rejected("expected an ISO 8601 UTC timestamp") from None


def add(value, minutes):
    return iso(when(value) + timedelta(minutes=minutes))


def matches(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def phrase(value):
    return isinstance(value, str) and bool(value.strip())


def unique_object(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicated JSON field")
    return obj


def parse(body):
    require(isinstance(body, str) and len(body) <= 32768, "invalid body size")
    body = body.removeprefix(MARKER).strip()
    if body.startswith("```json\n") and "\n```" in body:
        fenced, remaining = body[8:].split("\n```", 1)
        # The issue template includes instructions outside the OPEN object.
        require(not remaining.strip(), "expected only one JSON object")
        body = fenced
    try:
        data = json.loads(body, object_pairs_hook=unique_object)
    except (json.JSONDecodeError, RecursionError):
        raise Rejected("expected one JSON object") from None
    require(isinstance(data, dict) and isinstance(data.get("type"), str)
            and data["type"] in FIELDS, "unknown event type")
    required, optional = FIELDS[data["type"]]
    required = set((BASE + " " + required).split())
    allowed = required | set(optional.split())
    require(required <= data.keys() <= allowed, "missing or unexpected event fields")
    require(type(data["schema"]) is int and data["schema"] == 1, "unknown schema")
    require(matches(IDENT, data["task"]) and type(data["attempt"]) is int
            and 1 <= data["attempt"] <= 999999
            and matches(IDENT, data["from"]) and matches(IDENT, data["to"]),
            "invalid task, attempt or role")
    prefix = f'{data["task"]}/{data["attempt"]}/{data["from"]}/'
    require(matches(re.escape(prefix) + r"[1-9][0-9]{0,8}", data["event_id"]),
            "event ID must match task, attempt, producer and sequence")
    require(matches(HASH, data["contract"]), "invalid contract hash")
    for key, value in data.items():
        if key in {"schema", "attempt", "epoch"}:
            require(type(value) is int, "invalid integer field")
        elif key == "await_ui":
            require(type(value) is bool, "await_ui must be boolean")
        else:
            require(phrase(value) or (key == "payload" and "file" in data and value == ""),
                    "expected nonempty text fields")
            try:
                value.encode("utf-8")
            except UnicodeEncodeError:
                raise Rejected("invalid UTF-8 text") from None
    if "file" in data:
        require(data["payload"] == "", "use either an inline payload or file bytes")
    return data


def reference(value, repo):
    match = re.fullmatch(re.escape(repo) + r"@([0-9a-f]{40})/(.+)", value)
    require(match is not None, "expected a full commit reference in the delivery repo")
    commit, path = match.groups()
    require(all(part not in {"", ".", ".."} for part in path.split("/"))
            and not any(ord(char) < 32 or char == "\\" for char in path)
            and PurePosixPath(path).as_posix() == path, "invalid reference path")
    return commit, path


def ticket_key(msg):
    return f'{msg["task"]}/{msg["attempt"]}'


def work_window(check, report, now, minutes=10):
    require(now < when(check) <= now + timedelta(minutes=minutes)
            and when(report) >= when(check), "check or report deadline outside work window")


def active_override(ticket, at, scope):
    return any(item["scope"] == scope and when(item["expires"]) > at
               for item in ticket["overrides"])


def held(tickets, worker, at):
    for key, ticket in tickets.items():
        if active_override(ticket, at, key):
            continue
        work = ticket["work"]
        if (ticket["open"]["worker"] == worker and work
                and at >= min(when(work["check_by"]), when(work["report_by"]))):
            return True
        for job in ticket["jobs"].values():
            if (job["missed"] or at >= when(job["due"])) and worker in {
                    ticket["open"]["worker"], job["holder"], job.get("late_holder")}:
                return True
    return False


def record(msg, data, source, at):
    return {"message": msg, "body_sha256": digest(data), "size": len(data),
            "source_id": source["id"], "principal_id": source["user"]["id"],
            "created_at": source["created_at"], "recorded_at": iso(at)}


def system_record(ticket, event_id, kind, text, at):
    msg = {"type": kind, "event_id": event_id, "payload": text}
    saved = record(msg, text.encode(), {"id": event_id, "user": {"id": None},
                                        "created_at": iso(at)}, at)
    ticket["events"][event_id] = saved
    return saved


def notice(ticket, event, kind, recipient, at, due, detail):
    key = f"{event}/{kind}/{recipient}"
    ticket["notices"].setdefault(key, {"kind": kind, "recipient": recipient,
                                      "target": event, "at": iso(at),
                                      "due": due, "detail": detail})
    return key


def settle_wake(ticket, target, event_id, kind):
    for alert in ticket["notices"].values():
        if alert["target"] == target and alert["kind"] == kind:
            alert["resolved_by"] = event_id


def job_record(holder, due, epoch=1, missed=None):
    return {"phase": "decision", "holder": holder, "due": due,
            "epoch": epoch, "missed": missed, "decision": None}


def clock(tickets, now, observed=None):
    observed = observed or now
    for ticket in tickets.values():
        opened = ticket["open"]
        work = ticket["work"]
        deputy = opened["deputy"]
        if work:
            due = min(work["check_by"], work["report_by"])
            if now >= when(due):
                event = f'{opened["event_id"]}/timeout/{due}'
                system_record(ticket, event, "TIMEOUT", "blocked_unknown", observed)
                job = job_record(deputy, add(due, 5), epoch=2, missed=due)
                job.update(phase="oncall", late_holder=opened["worker"])
                ticket["jobs"][event] = job
                ticket["events"][event]["obligation_epoch"] = job["epoch"]
                ticket["work"] = None
                notice(ticket, event, "HOLD", opened["worker"], observed, due, "blocked_unknown")
                notice(ticket, event, "LATE", opened["lead"], observed, due, "worker signal missing")
                notice(ticket, event, "TRANSFER", deputy, observed, job["due"], "inspect the session")
        for target, job in list(ticket["jobs"].items()):
            expired = now >= when(job["due"])
            if expired and (job["phase"] == "pickup" or
                            (job["phase"] == "decision" and not job["missed"])):
                due = job["due"]
                job.update(missed=job["missed"] or due, late_holder=job["holder"], epoch=job["epoch"] + 1)
                notice(ticket, target, "HOLD", opened["worker"], observed, due, "deadline missed")
                if job["phase"] == "pickup":
                    incident = f'{job["decision"]}/pickup-timeout'
                    system_record(ticket, incident, "TIMEOUT", "pickup deadline missed", observed)
                    ticket.setdefault("closed_obligations", {})[job["decision"]] = {
                        "epoch": job["epoch"], "event_id": incident, "at": iso(observed)}
                    job["original"] = target
                    job["late_pickup"] = job["decision"]
                    del ticket["jobs"][target]
                    ticket["jobs"][incident] = job
                    target = incident
                job.update(phase="oncall", holder=deputy, due=add(due, 5))
                notice(ticket, target, "TRANSFER", deputy, observed, job["due"], "take over the handoff")
            if job["missed"] and (now >= when(add(job["missed"], 10))
                                  or (now >= when(job["due"]) and job["phase"] == "deputy")):
                notice(ticket, target, "INCIDENT", "oncall", observed, add(job["missed"], 15),
                       "an overdue handoff needs a response")
            if job["phase"] == "oncall" and now >= when(job["due"]):
                notice(ticket, target, "PICKUP_OVERDUE", deputy, observed, job["due"],
                       "no deputy pickup recorded")
            if target in ticket["events"]:
                ticket["events"][target]["obligation_epoch"] = job["epoch"]


def resolve_pickup(ticket, msg, now, maestro_done):
    candidates = [(target, job) for target, job in ticket["jobs"].items()
                  if msg["reply_to"] in {job["decision"], job.get("late_pickup")} or (
                      target == msg["reply_to"] and job["phase"] == "oncall")]
    require(len(candidates) == 1, "PICKUP does not match an active obligation")
    target, job = candidates[0]
    previous = ticket["events"][msg["reply_to"]]
    instruction = previous["message"]
    oncall = instruction.get("type") != "DECIDE"
    expected = job["holder"] if oncall else instruction["next_holder"]
    destination = ticket["open"]["lead"] if oncall else instruction["from"]
    require(msg["from"] == expected and msg["to"] == destination
            and msg["decision_sha256"] == previous["body_sha256"],
            "PICKUP actor or decision hash differs")
    require(msg["observed"].strip().lower() not in EMPTY_ACK,
            "PICKUP requires the result of the first action")
    if oncall:
        job.update(phase="deputy", due=add(iso(now), 5))
        settle_wake(ticket, target, msg["event_id"], "TRANSFER")
        return
    act = instruction["action"]
    worker = ticket["open"]["worker"]
    if act == "route_approval":
        del ticket["jobs"][target]
        job.update(phase="deputy", holder=instruction["from"], decision=None,
                   due=add(iso(now), 5))
        job["original"] = job.get("original") or target
        job.pop("late_pickup", None)
        ticket["jobs"][msg["event_id"]] = job
        ticket.setdefault("closed_obligations", {})[msg["reply_to"]] = {
            "epoch": job["epoch"], "event_id": msg["event_id"], "at": iso(now)}
        settle_wake(ticket, msg["reply_to"], msg["event_id"], "ACTION")
        return
    if act in {"complete", "stop", "handoff"}:
        require(len(ticket["jobs"]) == 1 and (act != "complete" or ticket["work"] is None),
                "other obligations are still open")
        require(act != "complete" or maestro_done, "Maestro grade has not reached SHIP")
        ticket["closed"] = True
        ticket["work"] = None
    elif msg["from"] == worker and act != "resolve_conflict" and ticket["work"] is None:
        # A question can outlive the work window, even through a routed or late pickup.
        cause = ticket["events"][instruction["reply_to"]]["message"]
        while "reply_to" in cause or cause["event_id"].endswith("/pickup-timeout"):
            prior = cause.get("reply_to") or cause["event_id"].removesuffix("/pickup-timeout")
            cause = ticket["events"][prior]["message"]
        if cause["type"] != "QUESTION":
            require("next_check_by" in msg and "report_by" in msg,
                    "resuming work needs both deadlines")
            work_window(msg["next_check_by"], msg["report_by"], now)
            ticket["work"] = {"check_by": msg["next_check_by"], "report_by": msg["report_by"]}
    del ticket["jobs"][target]
    evidence = {"epoch": job["epoch"], "event_id": msg["event_id"], "at": iso(now)}
    for name in {target, job.get("original"), msg["reply_to"]}:
        if name:
            ticket.setdefault("closed_obligations", {})[name] = evidence
    settle_wake(ticket, target, msg["event_id"], "TRANSFER")
    settle_wake(ticket, msg["reply_to"], msg["event_id"], "ACTION")
    if job["missed"]:
        notice(ticket, target, "CLEARED", worker, now, iso(now), "action and pickup recorded")


def intake(tickets, msg, saved, issue, roles, now, fleet_ok, maestro_open, maestro_done,
           *, guard_approval):
    who = msg["from"]
    kind = msg["type"]
    key = ticket_key(msg)
    observed = when(saved["recorded_at"])
    require(who in roles and roles[who]["id"] == saved["principal_id"] and msg["to"] in roles,
            "sender or destination is not authorized by the role table")
    ticket = tickets.get(key)
    if ticket:
        require(issue == ticket["issue"] and msg["contract"] == ticket["open"]["contract"],
                "issue or contract differs from OPEN")
        old = ticket["events"].get(msg["event_id"])
        if old:
            if old["message"] == msg and old["body_sha256"] == saved["body_sha256"]:
                return old
            conflict = f'{msg["event_id"]}/conflict/{digest(dump(msg).encode())}/{saved["body_sha256"]}'
            if conflict not in ticket["events"]:
                saved["conflicts_with"] = old["source_id"]
                ticket["events"][conflict] = saved
                due = iso(observed)
                job = job_record(ticket["open"]["deputy"], add(due, 5), epoch=2, missed=due)
                saved["obligation_epoch"] = job["epoch"]
                ticket["jobs"][conflict] = job
                notice(ticket, conflict, "HOLD", ticket["open"]["deputy"], observed, due,
                       "same event ID has different content")
            return ticket["events"][conflict]
    seq = int(msg["event_id"].rsplit("/", 1)[1])
    if kind == "OPEN":
        require(not ticket, "attempt already open")
        require(all(t["issue"] == issue and t["closed"] and t["dispatched"]
                    for t in tickets.values() if t["open"]["task"] == msg["task"]),
                "use the same issue and finish the previous attempt")
        require(all(t["open"]["task"] == msg["task"] or t["issue"] != issue
                    for t in tickets.values()), "issue already belongs to another task")
        require(msg["attempt"] == 1 + max((t["open"]["attempt"] for t in tickets.values()
                                         if t["open"]["task"] == msg["task"]), default=0),
                "attempt sequence has a gap")
        worker, lead, deputy = (msg[role] for role in ("worker", "lead", "deputy"))
        require(who == lead and msg["to"] == worker and worker in roles and deputy in roles
                and len({worker, lead, deputy}) == 3
                and "lead" in roles[lead]["permissions"] and "deputy" in roles[deputy]["permissions"],
                "OPEN requires distinct authorized lead, deputy and worker")
        require(fleet_ok and not held(tickets, worker, now), "dispatch HOLD")
        require(seq == 1 and msg["policy"] == "normal", "invalid OPEN sequence or policy")
        work_window(msg["check_by"], msg["report_by"], now)
        ticket = {"issue": issue, "open": msg, "events": {}, "seq": {}, "jobs": {},
                  "work": {"check_by": msg["check_by"], "report_by": msg["report_by"]},
                  "notices": {}, "overrides": [], "closed": False, "dispatched": False,
                  "progress": [], "maestro": maestro_open(msg)}
        tickets[key] = ticket
    else:
        if ticket is None:
            raise Gap("waiting for OPEN")
        opened = ticket["open"]
        worker = opened["worker"]
        require(not ticket["closed"] or kind == "OVERRIDE", "attempt already closed")
        if seq > ticket["seq"].get(who, 0) + 1:
            raise Gap("waiting for missing sequence")
        require(seq > ticket["seq"].get(who, 0), "sequence already used")
        if kind in REPORTS:
            allowed = {opened["lead"], opened["deputy"]}
            require(who == worker and msg["to"] in allowed, "report actor or destination differs")
            holder = opened["lead"]
            if any(job.get("late_holder") == worker and job["missed"]
                   for job in ticket["jobs"].values()):
                holder = opened["deputy"]
            due = add(saved["created_at"], REPORTS[kind])
            job = job_record(holder, due)
            saved["obligation_epoch"] = job["epoch"]
            ticket["jobs"][msg["event_id"]] = job
            notice(ticket, msg["event_id"], "ACTION", holder, observed, due, kind)
            if kind in {"BLOCKED", "ERROR", "RESULT"}:
                ticket["work"] = None
        elif kind == "PROXY":
            job = ticket["jobs"].get(msg["reply_to"])
            require(job and who == job["holder"] == opened["deputy"] and msg["to"] == worker
                    and job["missed"] and job["phase"] in {"deputy", "oncall"}
                    and matches(r"chat:[A-Za-z0-9_/-]{1,180}", msg["source"]),
                    "PROXY needs a sourced active deputy investigation")
            job = ticket["jobs"].pop(msg["reply_to"])
            job["original"] = job.get("original") or msg["reply_to"]
            ticket["jobs"][msg["event_id"]] = job
        elif kind == "PROGRESS":
            work = ticket["work"]
            seen = ticket["progress"]
            require(who == worker and msg["to"] == opened["lead"] and work
                    and all(msg["milestone"] != prev[0] and msg["evidence_ref"] != prev[1]
                            and saved["evidence_sha256"] != prev[2] and saved["body_sha256"] != prev[3]
                            for prev in seen), "progress requires a new milestone and evidence")
            work["check_by"] = add(saved["created_at"], 5 if msg.get("await_ui") else 10)
            seen.append([msg["milestone"], msg["evidence_ref"],
                         saved["evidence_sha256"], saved["body_sha256"]])
        elif kind == "DECIDE":
            target = msg["reply_to"]
            job = ticket["jobs"].get(target)
            require(job and job["phase"] in {"decision", "deputy"}
                    and who == msg["holder"] == job["holder"] and msg["epoch"] == job["epoch"],
                    "decision slot or holder epoch differs")
            linked = ticket["events"][target]
            require(msg["body_sha256"] == linked["body_sha256"], "decision target hash differs")
            action = msg["action"]
            dest = msg["next_holder"]
            require(action in ACTIONS and dest in roles and msg["to"] == dest
                    and msg["instruction"].strip().lower() not in EMPTY_ACK,
                    "decision requires a concrete action and instruction")
            if linked["message"]["type"] in {"BLOCKED", "ERROR", "PROXY", "TIMEOUT"}:
                require(action not in {"answer", "complete"}, "blocker requires mitigation, routing or stop")
            require(now < when(msg["pickup_by"]) <= when(saved["created_at"]) + timedelta(minutes=5),
                    "pickup deadline outside the five-minute window")
            if action == "provide_input":
                require("input" in msg and dest == worker, "replacement input and worker required")
            if action in {"answer", "complete", "stop", "resolve_conflict", "request_changes"}:
                require(dest == worker, "worker must confirm the decision")
            if action == "complete":
                require(linked["message"]["type"] == "RESULT", "completion requires a RESULT")
            if action == "resolve_conflict" or "conflicts_with" in linked:
                require(action == "resolve_conflict" and "conflicts_with" in linked,
                        "conflict needs explicit adjudication")
            if action == "route_approval":
                require("approver" in roles[dest]["permissions"] and "evidence_ref" in msg
                        and msg.get("observation") == "approval_observed" and "approval_scope" in msg,
                        "approval routing requires observation and an authorized recipient")
            if action == "handoff":
                child = tickets.get(msg.get("child"))
                require(child and child is not ticket and not child["closed"]
                        and child["open"]["worker"] == dest,
                        "handoff requires an open follow-up ticket assigned to the recipient")
            if "report_by" in msg or "reason" in msg:
                require("report_by" in msg and phrase(msg.get("reason"))
                        and msg["reason"].strip().lower() not in EMPTY_ACK,
                        "report deadline approval requires a reason and new deadline")
                work = ticket["work"]
                require(work and observed < when(work["report_by"]),
                        "report deadline approval requires active work before its deadline")
                require(not ticket.get("report_deadline_approval"),
                        "report deadline already changed this attempt")
                proposed = when(msg["report_by"])
                require(proposed > observed and msg["report_by"] != work["report_by"],
                        "report deadline approval requires a different future deadline")
                guard_approval(min(when(work["report_by"]), proposed))
                work["report_by"] = msg["report_by"]
                ticket["report_deadline_approval"] = msg["event_id"]
            job.update(phase="pickup", holder=dest, due=msg["pickup_by"], decision=msg["event_id"])
            saved["obligation_epoch"] = job["epoch"]
            settle_wake(ticket, target, msg["event_id"], "ACTION")
            notice(ticket, msg["event_id"], "ACTION", dest, observed, job["due"], action)
        elif kind == "PICKUP":
            resolve_pickup(ticket, msg, now, maestro_done(ticket))
        elif kind == "OVERRIDE":
            require(who == msg["owner"] and "override" in roles[who]["permissions"]
                    and msg["to"] == opened["worker"] and msg["scope"] in {key, "fleet"}
                    and when(msg["expires"]) > observed, "invalid override authority, scope or expiry")
            ticket["overrides"].append(msg)
            notice(ticket, msg["event_id"], "OVERRIDE", worker, observed, msg["expires"], msg["scope"])
        elif kind in {"GRADE_ACK", "GRADE_VERDICT"}:
            grade = ticket["maestro"]
            require(grade and who == grade["grader"] and msg["to"] == worker
                    and "grader" in roles[who]["permissions"]
                    and matches(r"[0-9a-f]{40}", msg["commit"]),
                    "only the designated grader can act on the submitted commit")
            if kind == "GRADE_VERDICT":
                require(msg["verdict"] in {"ship", "bounce"} and matches(HASH, msg["diff_hash"])
                        and matches(IDENT, msg["case_id"]) and matches(HASH, msg["evidence_hash"]),
                        "verdict requires result and evidence binding")
    ticket["events"][msg["event_id"]] = saved
    ticket["seq"][who] = seq
    return saved
