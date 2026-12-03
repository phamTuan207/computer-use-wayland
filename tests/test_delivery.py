"""Offline state transitions, GitHub transport requests and fail-closed cases."""

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/delivery"))
from core import ROOT, Rejected, add, digest, dump, iso  # noqa: E402
from github import GitHub, Unavailable  # noqa: E402
from rehearse import ACCOUNTS, CONFIG, SHA, START, Fixture, message, opening  # noqa: E402
from scan import Scan, path_for, scan_bytes  # noqa: E402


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

    def blocker(self, task="TEST", number=1):
        msg = message(task, "marin", 1, "BLOCKED", "muse", needs="file",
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
        self.assertIn("progress requires a new milestone and evidence", self.reflected())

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
        with patch.object(remote, "request", side_effect=responses) as request:
            self.assertEqual(remote.commit("head", "old-tree", {f"{ROOT}/index.json": {}}), "commit")
        tree, commit, update, read_back = request.call_args_list
        self.assertEqual(tree.args[2]["base_tree"], "old-tree")
        self.assertEqual(commit.args[2]["parents"], ["head"])
        self.assertEqual(update.args[2], {"sha": "commit", "force": False})
        self.assertEqual(read_back.args, (remote.ref,))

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
