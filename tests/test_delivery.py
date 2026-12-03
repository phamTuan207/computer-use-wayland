"""Offline state transitions, GitHub transport requests and fail-closed cases."""

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/delivery"))
from core import ROOT, Rejected, add, digest, dump, iso, when  # noqa: E402
from github import GitHub, Race, Unavailable  # noqa: E402
from rehearse import ACCOUNTS, CONFIG, SHA, START, Fixture, decision, message, opening, pickup  # noqa: E402
from scan import Scan, path_for, receipt_marker, result_exit, scan_bytes  # noqa: E402


class DeliveryTest(unittest.TestCase):
    def setUp(self):
        self.fx = Fixture()
        self.scan()
        self.scan("laptop")

    def scan(self, instance="vm", **kwargs):
        return Scan(CONFIG, self.fx, instance, instance + "-test", check=lambda *_: None,
                    wake=self.fx.wake).run(**kwargs)

    def open(self, number=1, task="TEST"):
        self.fx.open(number, opening(task, "marin", iso(self.fx.at)))
        self.assertIsNotNone(self.scan(dispatch=task + "/1")["dispatch"])

    def blocker(self, task="TEST", number=1, seq=1):
        msg = message(task, "marin", seq, "BLOCKED", "muse", needs="file",
                      payload="Could not read the attachment.")
        self.fx.publish(number, msg)
        self.scan()
        return msg

    def reply(self, blocker, seq, **overrides):
        return message("TEST", "muse", seq, "DECIDE", "marin", **{
            "reply_to": blocker["event_id"], "holder": "muse", "epoch": 1,
            "action": "provide_input", "next_holder": "marin",
            "body_sha256": digest(blocker["payload"].encode()),
            "instruction": "Open the replacement.", "pickup_by": add(iso(self.fx.at), 5),
            "payload": "Open the replacement.", "input": CONFIG["repo"] + "@" + SHA + "/replacement.txt",
            **overrides,
        })

    def state(self):
        return self.fx.read_ticket("TEST")

    def reflected(self):
        return "\n".join(c["body"] for c in self.fx.comments(1)
                         if c["user"]["id"] in CONFIG["scanners"].values())

    def question(self, seq):
        event = message("TEST", "marin", seq, "QUESTION", "muse",
                        needs="answer", payload="Which section should I read?")
        self.fx.publish(1, event)
        self.scan()
        return event

    def confirmed(self, decision, seq, **fields):
        event = pickup("TEST", "marin", seq, decision["from"], decision["event_id"],
                       self.state()["events"][decision["event_id"]], "Opened section one.",
                       **fields)
        self.fx.publish(1, event)
        self.scan()
        self.assertIn(event["event_id"], self.state()["events"])

    def progress(self, seq, minute, instance="vm"):
        self.fx.minute(minute)
        name = f"milestone-{minute}.txt"
        self.fx.payloads[name] = f"New progress evidence {minute}".encode()
        self.fx.publish(1, message("TEST", "marin", seq, "PROGRESS", "muse",
                                   milestone=f"Milestone {minute}",
                                   evidence_ref=CONFIG["repo"] + "@" + SHA + "/" + name,
                                   payload=f"Completed section {minute}"))
        self.scan(instance)

    def test_pinned_payload_uses_original_bytes_and_deduplicates(self):
        self.open()
        ref = CONFIG["repo"] + "@" + SHA + "/replacement.txt"
        raw = self.fx.payloads["replacement.txt"]
        report = message("TEST", "marin", 1, "RESULT", "muse", evidence_ref=ref,
                         file=ref, body_sha256=digest(raw), payload="")
        self.fx.publish(1, report)
        self.fx.publish(1, report)
        self.scan()
        event = self.state()["events"][report["event_id"]]
        self.assertEqual((event["body_sha256"], event["size"]), (digest(raw), len(raw)))
        self.assertEqual(self.fx.files[path_for("TEST/1", report["event_id"])], event)
        self.assertEqual(self.reflected().count("ACCEPTED `TEST/1/marin/1`"), 2)
        before = len(self.fx.comments(1))
        self.scan()
        self.assertEqual(len(self.fx.comments(1)), before)

    def test_conflicting_id_preserves_both_versions_and_blocks_other_assignment(self):
        self.open()
        original = self.blocker()
        self.fx.open(2, opening("OTHER", "marin", START))
        self.scan()
        self.fx.publish(1, {**original, "needs": "permission"})
        self.assertEqual(self.scan(dispatch="OTHER/1")["gate_error"], "dispatch HOLD")
        events = self.state()["events"]
        conflict_id = next(key for key in events if "/conflict/" in key)
        self.assertEqual(events[conflict_id]["conflicts_with"], events[original["event_id"]]["source_id"])
        self.assertEqual(events[original["event_id"]]["message"], original)
        self.assertEqual(events[conflict_id]["message"]["needs"], "permission")
        self.assertIn("HOLD (conflict)", self.reflected())

    def test_invalid_hash_and_empty_ack_keep_original_deadline(self):
        self.open()
        blocker = self.blocker()
        self.fx.minute(1)
        self.fx.publish(1, self.reply(blocker, 2, body_sha256="0" * 64))
        self.fx.publish(1, self.reply(blocker, 3, instruction="đã xem"))
        self.scan()
        job = self.state()["jobs"][blocker["event_id"]]
        self.assertEqual((job["phase"], job["due"]), ("decision", add(START, 5)))
        self.assertIn("target hash differs", self.reflected())
        self.assertIn("requires a concrete action", self.reflected())
        self.fx.publish(1, self.reply(blocker, 4))
        self.scan()
        self.assertEqual(self.state()["jobs"][blocker["event_id"]]["phase"], "pickup")

    def test_old_epoch_rejected_at_deadline_and_lost_write_recomputed(self):
        self.open()
        blocker = self.blocker()
        self.fx.minute(5)
        self.fx.publish(1, self.reply(blocker, 2))
        self.fx.conflict = True
        self.scan("laptop")
        state = self.state()
        self.assertEqual(state["jobs"][blocker["event_id"]]["epoch"], 2)
        self.assertEqual(state["jobs"][blocker["event_id"]]["holder"], "maki")
        self.assertIn("holder epoch differs", self.reflected())
        self.assertEqual(sum(w["route"] == "oncall" for w in self.fx.wakes), 1)

    def test_edited_and_forged_sources_rejected_without_rewriting_receipt(self):
        self.open()
        blocker = self.blocker()
        newest = self.fx.issue_list[1]["comments"]
        original = next(c for c in newest if c["body"] == dump(blocker))
        original["body"] = dump({**blocker, "payload": "changed"})
        self.fx.post(1, ACCOUNTS["mei"][0], dump(self.reply(blocker, 2)))
        new = self.fx.publish(1, message("TEST", "marin", 2, "BLOCKED", "muse",
                                         needs="file", payload="New message."))
        new["edited"] = True
        self.scan()
        self.assertEqual(self.state()["events"][blocker["event_id"]]["message"], blocker)
        self.assertIn("not authorized", self.reflected())
        self.assertIn("edited before intake", self.reflected())

    def test_machine_heartbeat_loss_blocks_and_alerts_at_fifteen_minutes(self):
        self.open()
        self.fx.minute(5)
        self.scan()
        self.fx.minute(11)
        result = self.scan()
        self.assertTrue(result["fleet_hold"])
        self.assertEqual(result["stale_scanners"], ["laptop"])
        self.assertTrue(any(w["alert"]["kind"] == "SCANNER_INCIDENT"
                            and w["alert"]["due"] == add(START, 15) for w in self.fx.wakes))
        result = self.scan("laptop")
        self.assertFalse(result["fleet_hold"])

    def test_partial_pagination_does_not_write_success_heartbeat(self):
        self.open()
        head = self.fx.head()
        with patch.object(self.fx, "comments", return_value=[]):
            with self.assertRaisesRegex(Unavailable, "changed during pagination"):
                self.scan()
        self.assertEqual(self.fx.head(), head)

    def test_sensor_does_not_extend_deadlines_and_closed_issue_reopens(self):
        self.open()
        self.fx.minute(1)
        issue = self.fx.issue_list[1]
        issue.update(state="closed", closed_at=iso(self.fx.at))
        signal = {"ticket": "TEST/1", "source": "file:review/1"}
        self.scan(signal=signal)
        self.scan(signal=signal)
        self.assertEqual(self.state()["work"]["check_by"], add(START, 10))
        self.assertEqual(self.fx.issue(1)["state"], "open")
        self.assertEqual(sum(w["alert"]["kind"] == "SENSOR" for w in self.fx.wakes), 1)

    def test_repeat_progress_bytes_do_not_extend_deadline(self):
        self.open()
        ref = CONFIG["repo"] + "@" + SHA + "/"
        self.fx.minute(1)
        self.fx.publish(1, message("TEST", "marin", 1, "PROGRESS", "muse", await_ui=True,
                                   milestone="Entered note review.", evidence_ref=ref + "progress.txt",
                                   payload="At the approval step."))
        self.scan()
        self.fx.minute(2)
        self.fx.payloads["duplicate.txt"] = self.fx.payloads["progress.txt"]
        self.fx.publish(1, message("TEST", "marin", 2, "PROGRESS", "muse",
                                   milestone="At the same step.", evidence_ref=ref + "duplicate.txt",
                                   payload="Waiting at the approval step."))
        self.scan()
        self.assertEqual(self.state()["work"]["check_by"], add(START, 6))
        self.assertEqual(self.state()["work"]["report_by"], add(START, 30))
        self.assertIn("progress requires a new milestone and evidence", self.reflected())

    def test_worker_cannot_extend_report_deadline_without_authorization(self):
        self.open()
        self.fx.minute(1)
        question = self.question(1)
        self.fx.minute(2)
        reply = self.reply(question, 2, action="answer", instruction="Read section one.",
                           payload="Read section one.")
        self.fx.publish(1, reply)
        self.scan()
        self.fx.minute(3)
        self.confirmed(reply, 2, next_check_by=add(START, 13), report_by=add(START, 10000))
        work = self.state()["work"]
        for seq, minute, instance in [(3, 12, "laptop"), (4, 21, "vm"), (5, 29, "laptop")]:
            self.progress(seq, minute, instance)
        self.fx.minute(31)
        self.fx.open(2, opening("NEXT", "marin", iso(self.fx.at)))
        result = self.scan(dispatch="NEXT/1")
        with self.subTest("original deadline"):
            self.assertEqual(work["report_by"], "2030-01-01T09:30:00Z")
        with self.subTest("original checkpoint"):
            self.assertEqual(work["check_by"], "2030-01-01T09:10:00Z")
        with self.subTest("dispatch after deadline"):
            self.assertIsNone(result["dispatch"])
            self.assertTrue(any("DEFERRED: dispatch HOLD" in c["body"]
                                for c in self.fx.comments(2)))

    def test_delivery_gate_holds_on_final_deadline_with_fresh_progress(self):
        self.open()
        for seq, minute, instance in [(1, 9, "laptop"), (2, 18, "vm"), (3, 27, "laptop")]:
            self.progress(seq, minute, instance)
        self.assertEqual(self.state()["work"],
                         {"check_by": add(START, 37), "report_by": add(START, 30)})
        self.fx.open(2, opening("NEXT", "marin", iso(self.fx.at)))
        self.scan()
        self.assertIn("NEXT/1/muse/1", self.fx.read_ticket("NEXT")["events"])
        self.fx.minute(31)
        self.assertEqual(self.scan(dispatch="NEXT/1")["gate_error"], "dispatch HOLD")
        self.assertIn("TEST/1/muse/1/timeout/2030-01-01T09:30:00Z", self.state()["events"])

    def test_report_deadline_requires_holder_and_reason(self):
        self.open()
        question = self.question(1)
        self.fx.minute(1)
        forged = {**self.reply(question, 2, action="answer", holder="maki", report_by=add(START, 40),
                               reason="The review also needs a third section."),
                  "from": "maki", "event_id": "TEST/1/maki/1"}
        self.fx.publish(1, forged)
        self.scan()
        self.assertNotIn(forged["event_id"], self.state()["events"])
        self.assertIn("decision slot or holder epoch differs", self.reflected())
        for seq, fields in [(2, {}), (3, {"reason": "ok"})]:
            with self.subTest(fields=fields):
                reply = self.reply(question, seq, action="answer", report_by=add(START, 40), **fields)
                self.fx.publish(1, reply)
                self.scan()
                self.assertNotIn(reply["event_id"], self.state()["events"])
                self.assertIn("report deadline approval requires a reason", self.reflected())
        self.assertEqual(self.state()["work"]["report_by"], add(START, 30))

    def test_report_deadline_approval_must_be_recorded_before_expiry(self):
        for posted, scanned in [(31, 31), (30, 30), (29, 31)]:
            with self.subTest(posted=posted, scanned=scanned):
                self.setUp()
                self.open()
                for seq, minute, instance in [(1, 9, "laptop"), (2, 18, "vm"), (3, 27, "laptop")]:
                    self.progress(seq, minute, instance)
                question = self.question(4)
                self.fx.minute(posted)
                reply = self.reply(question, 2, action="answer", report_by=add(START, 40),
                                   reason="The review also needs a third section.")
                self.fx.publish(1, reply)
                self.fx.minute(scanned)
                self.scan()
                self.assertNotIn(reply["event_id"], self.state()["events"])
                self.assertIn("report deadline approval requires active work before its deadline",
                              self.reflected())
                self.assertIsNone(self.state()["work"])

    def test_report_deadline_approval_uses_input_read_completion_time(self):
        for seconds_from_deadline in (-1, 0, 1):
            with self.subTest(seconds_from_deadline=seconds_from_deadline):
                self.setUp()
                self.open()
                for seq, minute, instance in [(1, 9, "laptop"), (2, 18, "vm"), (3, 27, "laptop")]:
                    self.progress(seq, minute, instance)
                question = self.question(4)
                self.fx.open(2, opening("NEXT", "marin", iso(self.fx.at)))
                self.scan()
                self.assertIn("NEXT/1/muse/1", self.fx.read_ticket("NEXT")["events"])
                self.fx.minute(30 - 2 / 60)
                reply = self.reply(question, 2, action="answer", report_by=add(START, 40),
                                   reason="The review also needs a third section.")
                self.fx.publish(1, reply)
                payload = self.fx.payload

                def slow_payload(sha, path):
                    data = payload(sha, path)
                    self.fx.minute(30 + seconds_from_deadline / 60)
                    return data

                with patch.object(self.fx, "payload", side_effect=slow_payload) as read:
                    self.scan()
                read.assert_called_once_with(SHA, "replacement.txt")
                state = self.state()
                self.fx.minute(31)
                result = self.scan(dispatch="NEXT/1")
                if seconds_from_deadline < 0:
                    event = state["events"][reply["event_id"]]
                    self.assertEqual(event["recorded_at"], "2030-01-01T09:29:59Z")
                    self.assertEqual(state["work"]["report_by"], add(START, 40))
                    self.assertEqual(result["dispatch"]["task"], "NEXT")
                    self.fx.publish(1, reply)
                    self.scan()
                    self.assertEqual(self.state()["events"][reply["event_id"]], event)
                else:
                    self.assertNotIn(reply["event_id"], state["events"])
                    self.assertIn("report deadline approval requires active work before its deadline",
                                  self.reflected())
                    self.assertIn("TEST/1/muse/1/timeout/2030-01-01T09:30:00Z", state["events"])
                    self.assertIsNone(result["dispatch"])
                    self.assertEqual(result["gate_error"], "dispatch HOLD")

    def test_report_deadline_approval_is_rechecked_before_ledger_write(self):
        self.open()
        for seq, minute, instance in [(1, 9, "laptop"), (2, 18, "vm"), (3, 27, "laptop")]:
            self.progress(seq, minute, instance)
        question = self.question(4)
        self.fx.open(2, opening("NEXT", "marin", iso(self.fx.now())))
        self.scan()
        self.fx.minute(30 - 1 / 60)
        reply = self.reply(question, 2, action="answer", report_by=add(START, 40),
                           reason="The review also needs a third section.")
        self.fx.publish(1, reply)
        mention = self.fx.mention

        def slow_mention(principal):
            self.fx.minute(30)
            return mention(principal)

        with patch.object(self.fx, "mention", side_effect=slow_mention):
            self.scan()
        self.assertNotIn(reply["event_id"], self.state()["events"])
        self.assertIn("report deadline approval requires active work before its deadline",
                      self.reflected())
        self.fx.minute(31)
        self.assertEqual(self.scan(dispatch="NEXT/1")["gate_error"], "dispatch HOLD")

    def test_one_report_deadline_approval_per_attempt_survives_blocked(self):
        self.open()
        self.fx.minute(1)
        question = self.question(1)
        self.fx.minute(2)
        reply = self.reply(question, 2, action="answer", report_by=add(START, 40),
                           reason="The review also needs a third section.")
        self.fx.publish(1, reply)
        self.scan()
        event = self.state()["events"][reply["event_id"]]
        self.assertEqual(event["message"]["reason"], reply["reason"])
        self.assertEqual(self.state()["work"], {"check_by": add(START, 10), "report_by": add(START, 40)})
        self.fx.publish(1, reply)
        self.scan()
        self.assertEqual(self.state()["events"][reply["event_id"]], event)
        self.fx.minute(3)
        self.confirmed(reply, 2, next_check_by=add(START, 13), report_by=add(START, 10000))
        self.assertEqual(self.state()["work"], {"check_by": add(START, 10), "report_by": add(START, 40)})
        self.fx.minute(4)
        blocker = self.blocker(seq=3)
        self.assertIsNone(self.state()["work"])
        reply = self.reply(blocker, 3)
        self.fx.publish(1, reply)
        self.scan()
        self.fx.minute(5)
        self.confirmed(reply, 4, next_check_by=add(START, 14), report_by=add(START, 35))
        self.assertEqual(self.state()["work"], {"check_by": add(START, 14), "report_by": add(START, 35)})
        self.fx.minute(6)
        question = self.question(5)
        reply = self.reply(question, 4, action="answer", report_by=add(START, 50),
                           reason="A second request for review time.")
        self.fx.publish(1, reply)
        self.scan()
        self.assertNotIn(reply["event_id"], self.state()["events"])
        self.assertIn("report deadline already changed this attempt", self.reflected())
        self.assertEqual(self.state()["work"]["report_by"], add(START, 35))

    def test_question_pickup_does_not_restart_timed_out_work(self):
        for overdue_pickup in (False, True):
            with self.subTest(overdue_pickup=overdue_pickup):
                self.setUp()
                self.open()
                self.fx.minute(6)
                question = self.question(1)
                self.fx.minute(8)
                reply = self.reply(question, 2)
                self.fx.publish(1, reply)
                self.scan()
                self.fx.minute(10)
                if overdue_pickup:
                    self.fx.minute(13)
                    self.scan()
                    target = reply["event_id"] + "/pickup-timeout"
                    incident = self.state()["events"][target]
                    self.fx.publish(1, pickup("TEST", "maki", 1, "muse", target,
                                              incident, "Investigated the open question."))
                    self.scan()
                    reply = decision("TEST", 2, target, incident, "marin", "provide_input",
                                     iso(self.fx.at), input=reply["input"])
                    self.fx.publish(1, reply)
                    self.scan()
                self.confirmed(reply, 2, next_check_by=add(iso(self.fx.at), 10),
                               report_by=add(START, 10000))
                self.assertIsNone(self.state()["work"])
                self.assertIn("TEST/1/muse/1/timeout/2030-01-01T09:10:00Z", self.state()["jobs"])

    def test_scoped_override_expires_with_original_hold_intact(self):
        self.open()
        self.blocker()
        self.fx.minute(5)
        self.scan("laptop")
        self.fx.publish(1, message("TEST", "operator", 1, "OVERRIDE", "marin",
                                   scope="TEST/1", reason="Move an unrelated review before the shift ends.",
                                   owner="operator", expires=add(START, 7), payload="Temporary exception."))
        self.scan()
        self.fx.open(2, opening("FIRST", "marin", iso(self.fx.at)))
        self.assertIsNotNone(self.scan(dispatch="FIRST/1")["dispatch"])
        self.fx.minute(6)
        self.fx.open(3, opening("SECOND", "marin", iso(self.fx.at)))
        self.scan()
        self.fx.minute(7)
        self.assertEqual(self.scan(dispatch="SECOND/1")["gate_error"], "dispatch HOLD")

    def test_fast_forward_uses_single_parent_and_force_false(self):
        with patch.dict(os.environ, {"GH_TOKEN": "fixture-value"}):
            remote = GitHub(CONFIG)
        remote.author = {"name": "fixture", "email": "fixture-noreply"}
        responses = [({"sha": "tree"}, {}), ({"sha": "commit"}, {}),
                     ({"object": {"sha": "commit"}}, {}), ({"object": {"sha": "commit"}}, {})]
        with (patch.object(remote, "now", self.fx.now),
              patch.object(remote, "request", side_effect=responses) as request):
            self.assertEqual(remote.commit("head", "old-tree", {f"{ROOT}/index.json": {}},
                                           before=when(add(START, 1))), "commit")
        tree, commit, update, read_back = request.call_args_list
        self.assertEqual(tree.args[2]["base_tree"], "old-tree")
        self.assertEqual(commit.args[2]["parents"], ["head"])
        self.assertEqual(update.args[2], {"sha": "commit", "force": False})
        self.assertEqual(read_back.args, (remote.ref,))

    def test_fast_forward_stops_if_commit_preparation_crosses_approval_deadline(self):
        with patch.dict(os.environ, {"GH_TOKEN": "fixture-value"}):
            remote = GitHub(CONFIG)
        remote.author = {"name": "fixture", "email": "fixture-noreply"}
        deadline = when(add(START, 30))
        self.fx.minute(30 - 1 / 60)

        def prepare(path, method, data):
            if path.endswith("/git/trees") and method == "POST":
                return {"sha": "tree"}, {}
            if path.endswith("/git/commits") and method == "POST":
                self.fx.minute(30)
                return {"sha": "commit"}, {}
            self.fail(f"unexpected {method} {path}")

        with (patch.object(remote, "now", self.fx.now),
              patch.object(remote, "request", side_effect=prepare)):
            with self.assertRaisesRegex(Race, "report deadline elapsed before ledger write"):
                remote.commit("head", "old-tree", {f"{ROOT}/index.json": {}}, before=deadline)
        self.assertEqual(self.fx.now(), deadline)

    def test_public_repository_fails_before_actor_or_branch_requests(self):
        with patch.dict(os.environ, {"GH_TOKEN": "fixture-value"}):
            remote = GitHub(CONFIG)
        repo = {"full_name": CONFIG["repo"], "id": CONFIG["repo_id"],
                "private": False, "has_issues": True}
        with patch.object(remote, "request", return_value=(repo, {})) as request:
            with self.assertRaisesRegex(Unavailable, "repository identity, privacy"):
                remote.verify(CONFIG["scanners"]["vm"])
        request.assert_called_once_with("/repos/" + CONFIG["repo"])

    def test_privacy_check_rejects_address_without_reflecting_it(self):
        address = ("rehearsal" + chr(64) + "example.invalid").encode()
        with self.assertRaisesRegex(Rejected, "^payload rejected by the privacy or secret check$"):
            scan_bytes(address, lambda: 5)

    def notice_effect(self, obligation, kind="ACTION"):
        notice_key = next(key for key, alert in self.state()["notices"].items()
                          if alert["target"] == obligation and alert["kind"] == kind)
        return f"TEST/1/{notice_key}"

    def outbox(self):
        return self.fx.files[f"{ROOT}/index.json"]["outbox"]

    def test_reconcile_flags_and_restores_missing_outbox_effect(self):
        self.open()
        blocker = self.blocker()
        target = blocker["event_id"]
        effect = self.notice_effect(target) + "/comment"
        removed = self.outbox().pop(effect, None)
        self.assertIsNotNone(removed)
        result = self.scan()
        missing = [item for item in result["missing_reports"] if item["obligation"] == target]
        self.assertEqual([item["missing"] for item in missing], ["notice"])
        self.assertEqual(missing[0]["handler"], "muse")
        self.assertIn(effect, self.outbox())

    def test_reconcile_flags_dropped_delivery_evidence(self):
        self.open()
        self.fx.minute(1)
        report = message("TEST", "marin", 1, "QUESTION", "muse",
                         needs="answer", payload="Which section should I read?")
        self.fx.publish(1, report)
        with patch.object(self.fx, "comment", return_value=None):
            self.scan()
        effect = self.notice_effect(report["event_id"]) + "/comment"
        self.assertEqual(self.outbox()[effect]["status"], "ambiguous")
        marker = receipt_marker(effect)
        before = len(self.fx.comments(1))
        with patch.object(self.fx, "comment", wraps=self.fx.comment) as post:
            result = self.scan()
        self.assertFalse(any(marker in call.args[1] for call in post.call_args_list))
        self.assertEqual(len(self.fx.comments(1)), before)
        self.assertEqual(self.outbox()[effect]["status"], "ambiguous")
        missing = [item for item in result["missing_reports"]
                   if item["obligation"] == report["event_id"]]
        self.assertEqual([item["missing"] for item in missing], ["delivery"])
        self.assertEqual(missing[0]["handler"], "muse")

    def test_reconcile_ack_without_follow_up_decision_stays_open(self):
        self.open()
        blocker = self.blocker()
        target = blocker["event_id"]
        self.fx.minute(6)
        self.scan()
        self.assertEqual(self.state()["jobs"][target]["phase"], "oncall")
        self.fx.minute(7)
        ack = pickup("TEST", "maki", 1, "muse", target, self.state()["events"][target],
                     "Read the handoff and started the investigation.")
        self.fx.publish(1, ack)
        self.scan()
        self.assertEqual(self.state()["jobs"][target]["phase"], "deputy")
        self.fx.minute(13)
        result = self.scan()
        self.assertIn(target, self.state()["jobs"])
        self.assertFalse(self.state()["closed"])
        missing = [item for item in result["missing_reports"] if item["obligation"] == target]
        self.assertEqual([item["missing"] for item in missing], ["decision"])
        self.assertEqual(missing[0]["handler"], "maki")

    def test_reconcile_stale_closing_evidence_does_not_close(self):
        self.open()
        blocker = self.blocker()
        target = blocker["event_id"]
        self.fx.minute(6)
        self.scan()
        self.assertEqual(self.state()["jobs"][target]["epoch"], 2)
        self.assertEqual(self.state()["events"][target]["obligation_epoch"], 2)
        self.state()["closed_obligations"] = {
            target: {"epoch": 1, "event_id": "TEST/1/muse/99", "at": iso(self.fx.at)}
        }
        result = self.scan()
        missing = [item for item in result["missing_reports"] if item["obligation"] == target]
        self.assertEqual([item["missing"] for item in missing], ["evidence"])
        self.assertTrue(any(a["target"] == target and a["kind"] == "HOLD"
                            for a in self.state()["notices"].values()))
        self.assertIn(target, self.state()["jobs"])
        self.assertFalse(self.state()["closed"])
        self.fx.minute(7)
        self.fx.publish(1, pickup("TEST", "maki", 1, "muse", target,
                                  self.state()["events"][target],
                                  "Read the handoff and started the investigation."))
        self.scan()
        self.fx.minute(8)
        next_step = decision("TEST", 2, target, self.state()["events"][target], "marin",
                             "provide_input", iso(self.fx.at),
                             input=CONFIG["repo"] + "@" + SHA + "/replacement.txt")
        self.fx.publish(1, next_step)
        self.scan()
        self.fx.minute(9)
        self.fx.publish(1, pickup("TEST", "marin", 2, "maki", next_step["event_id"],
                                  self.state()["events"][next_step["event_id"]],
                                  "Opened the replacement and read its first sentence.",
                                  next_check_by=add(iso(self.fx.at), 10),
                                  report_by=add(iso(self.fx.at), 30)))
        result = self.scan()
        self.assertNotIn(target, self.state()["jobs"])
        evidence = self.state()["closed_obligations"][target]
        self.assertEqual(evidence["epoch"], 2)
        self.assertFalse([item for item in result["missing_reports"]
                          if item["obligation"] == target])

    def test_safe_redelivery_emits_one_comment_and_one_wake(self):
        self.open()
        blocker = self.blocker()
        target = blocker["event_id"]
        effect = self.notice_effect(target)
        marker = receipt_marker(effect + "/comment")
        self.scan()
        self.scan()
        bodies = [comment["body"] for comment in self.fx.comments(1) if marker in comment["body"]]
        self.assertEqual(len(bodies), 1)
        wakes = [item for item in self.fx.wakes if item["alert"].get("wake_id") == effect]
        self.assertEqual(len(wakes), 1)

    def test_safe_redelivery_restart_reads_back_prior_outcome(self):
        self.open()
        blocker = self.blocker()
        target = blocker["event_id"]
        effect = self.notice_effect(target)
        comment_effect = effect + "/comment"
        marker = receipt_marker(comment_effect)
        before = [comment["body"] for comment in self.fx.comments(1) if marker in comment["body"]]
        self.assertEqual(len(before), 1)
        item = self.outbox()[comment_effect]
        item["status"] = "pending"
        for field in ("observed_at", "claimed_at", "claimed_by"):
            item.pop(field, None)
        self.scan()
        self.assertEqual(self.outbox()[comment_effect]["status"], "observed")
        after = [comment["body"] for comment in self.fx.comments(1) if marker in comment["body"]]
        self.assertEqual(len(after), 1)
        wake_effect = effect + "/wake"
        wake = self.outbox()[wake_effect]
        wake["status"] = "pending"
        wake["tries"] = [{"at": iso(self.fx.at), "accepted": True, "received": True}]
        before_wakes = len(self.fx.wakes)
        self.scan()
        self.assertEqual(self.outbox()[wake_effect]["status"], "observed")
        self.assertEqual(len(self.fx.wakes), before_wakes)

    def test_reconcile_lists_every_expected_obligation_exactly_once(self):
        self.open()
        blocker = self.blocker()
        self.fx.minute(1)
        reply = self.reply(blocker, 2)
        self.fx.publish(1, reply)
        self.scan()
        self.confirmed(reply, 2, next_check_by=add(iso(self.fx.at), 10),
                       report_by=add(iso(self.fx.at), 30))
        scanner = Scan(CONFIG, self.fx, "vm", "vm-coverage", check=lambda *_: None,
                       wake=self.fx.wake)
        scanner.load()
        present, missing = scanner.reconcile(self.fx.now())
        expected = {blocker["event_id"], reply["event_id"],
                    self.state()["open"]["event_id"]}
        present_ids = [item["obligation"] for item in present]
        missing_ids = [item["obligation"] for item in missing]
        self.assertEqual(sorted(present_ids + missing_ids), sorted(expected))
        self.assertEqual(len(present_ids + missing_ids), len(set(present_ids + missing_ids)))
        self.assertFalse(set(present_ids) & set(missing_ids))

    def test_wake_crash_retry_reuses_wake_id_and_receiver_acts_once(self):
        self.open()
        blocker = self.blocker()
        target = blocker["event_id"]
        effect = self.notice_effect(target)
        wake_effect = effect + "/wake"
        item = self.outbox()[wake_effect]
        item["status"] = "claimed"
        item["claimed_at"] = iso(self.fx.at)
        item["claimed_by"] = "vm"
        item["tries"] = [{"at": iso(self.fx.at), "accepted": True, "received": False}]
        self.fx.minute(6)
        self.scan()
        raw = [w for w in self.fx.wakes if w["alert"].get("wake_id") == effect]
        self.assertEqual(len(raw), 2)
        acted = {}
        for wake in raw:
            acted.setdefault(wake["alert"]["wake_id"], wake)
        self.assertEqual(len(acted), 1)
        marker = receipt_marker(effect + "/comment")
        bodies = [comment["body"] for comment in self.fx.comments(1) if marker in comment["body"]]
        self.assertEqual(len(bodies), 1)
        self.assertGreaterEqual(len(self.outbox()[wake_effect]["tries"]), 2)

    def test_concurrent_deliver_posts_exactly_once(self):
        self.open()
        msg = message("TEST", "marin", 1, "BLOCKED", "muse", needs="file",
                      payload="Could not read the attachment.")
        self.fx.publish(1, msg)

        def make():
            return Scan(CONFIG, self.fx, "vm", "vm-test", check=lambda *_: None,
                        wake=self.fx.wake)

        s1 = make()
        s1.remote.verify(CONFIG["scanners"]["vm"])
        s1.load()
        s1.prepare(None)
        s2 = make()
        s2.remote.verify(CONFIG["scanners"]["vm"])
        s2.load()
        s2.prepare(None)
        effect = self.notice_effect(msg["event_id"])
        marker = receipt_marker(effect + "/comment")

        def counts():
            return (len([c for c in self.fx.comments(1) if marker in c["body"]]),
                    len([w for w in self.fx.wakes if w["alert"].get("wake_id") == effect]))

        self.assertEqual(counts(), (0, 0))
        s1.deliver()
        self.assertEqual(counts(), (1, 1))
        with self.assertRaises(Race):
            s2.deliver()
        self.assertEqual(counts(), (1, 1))
        self.scan()
        self.assertEqual(counts(), (1, 1))

    def test_result_exit_alarms_on_missing_reports(self):
        self.assertEqual(result_exit({"gate_error": None, "missing_reports": []}), 0)
        self.assertEqual(result_exit({"gate_error": "dispatch HOLD", "missing_reports": []}), 2)
        self.assertEqual(result_exit({"gate_error": None,
                                      "missing_reports": [{"obligation": "X"}]}), 3)
        self.assertEqual(result_exit({"gate_error": "dispatch HOLD",
                                      "missing_reports": [{"obligation": "X"}]}), 2)

    def test_missing_job_hold_effect_enqueued_same_scan(self):
        self.open()
        blocker = self.blocker()
        target = blocker["event_id"]
        del self.state()["jobs"][target]
        result = self.scan()
        missing = [item for item in result["missing_reports"] if item["obligation"] == target]
        self.assertEqual([item["missing"] for item in missing], ["job"])
        hold_key = next(key for key, alert in self.state()["notices"].items()
                        if alert["target"] == target and alert["kind"] == "HOLD")
        self.assertIn(f"TEST/1/{hold_key}/comment", self.outbox())
        self.assertTrue(any("HOLD" in comment["body"] and target in comment["body"]
                            for comment in self.fx.comments(1)))

    def test_pickup_timeout_incident_is_not_a_report_obligation(self):
        self.open()
        blocker = self.blocker()
        self.fx.minute(1)
        reply = self.reply(blocker, 2)
        self.fx.publish(1, reply)
        self.scan()
        self.fx.minute(7)
        self.scan()
        incident = reply["event_id"] + "/pickup-timeout"
        self.assertIn(incident, self.state()["events"])
        scanner = Scan(CONFIG, self.fx, "vm", "vm-marin", check=lambda *_: None,
                       wake=self.fx.wake)
        scanner.load()
        ticket = scanner.tickets["TEST/1"]
        ticket["jobs"].pop(incident, None)
        ticket.get("closed_obligations", {}).pop(incident, None)
        ticket["closed"] = True
        holds_before = {key for key, alert in ticket["notices"].items()
                        if alert["kind"] == "HOLD" and alert["target"] == incident}
        present, missing = scanner.reconcile(self.fx.now())
        self.assertNotIn(incident, [item["obligation"] for item in missing])
        self.assertEqual({key for key, alert in ticket["notices"].items()
                          if alert["kind"] == "HOLD" and alert["target"] == incident}, holds_before)

    @unittest.skipUnless(os.environ.get("DELIVERY_MAESTRO_CLI"), "set DELIVERY_MAESTRO_CLI for CLI integration")
    def test_grading_reuses_maestro_store_and_binds_the_submitted_commit(self):
        roles = CONFIG["roles"]
        graded = {**roles,
                  "marin": {**roles["marin"], "family": "author-cli"},
                  "approver": {**roles["approver"], "permissions": ["grader"], "family": "grade-cli"}}
        with patch.dict(CONFIG, {"roles": graded, "maestro": os.environ["DELIVERY_MAESTRO_CLI"]}):
            self.fx.open(1, {**opening("TEST", "marin", START), "grader": "approver/grade-cli"})
            self.assertIsNotNone(self.scan(dispatch="TEST/1")["dispatch"])
            self.assertEqual(self.state()["maestro"]["state"], "open")
            ref = CONFIG["repo"] + "@" + SHA + "/replacement.txt"
            self.fx.publish(1, message("TEST", "marin", 1, "RESULT", "muse", evidence_ref=ref,
                                       payload="Test grading submission."))
            self.scan()
            self.assertEqual(self.state()["maestro"]["submitted_sha"], SHA)
            ack = message("TEST", "approver", 1, "GRADE_ACK", "marin",
                          commit="b" * 40, payload="Read the test evidence.")
            self.fx.publish(1, ack)
            self.scan()
            self.assertEqual(self.state()["maestro"]["state"], "submitted")
            self.fx.publish(1, {**ack, "commit": SHA})
            self.scan()
            self.assertEqual(self.state()["maestro"]["state"], "acked")
            self.fx.publish(1, message("TEST", "approver", 2, "GRADE_VERDICT", "marin",
                                       commit=SHA, verdict="ship", case_id="test-grade",
                                       diff_hash=digest(b"test diff"), evidence_hash=digest(b"test evidence"),
                                       payload="Test grading disposition."))
            self.scan()
            self.assertEqual(self.state()["maestro"]["verdict_sha"], SHA)
            self.assertEqual(self.fx.files[f"{ROOT}/TEST/1/maestro.json"]["state"], "ship")


if __name__ == "__main__":
    unittest.main()
