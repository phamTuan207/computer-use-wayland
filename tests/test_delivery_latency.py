"""Seeded proof for end-to-end latency measurement in the delivery rehearsal."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/delivery"))
from core import ROOT, held, iso, when  # noqa: E402
from rehearse import CONFIG, Fixture, LatencyObserver, message, opening, pickup  # noqa: E402
from scan import Scan  # noqa: E402


class FakeClock:
    """Monotonic clock that only moves when a test sets it."""

    def __init__(self, seconds=0.0):
        self.seconds = seconds

    def __call__(self):
        return self.seconds


class LatencyTest(unittest.TestCase):
    def setUp(self):
        self.fx = Fixture()
        self.scan()
        self.scan("laptop")

    def scan(self, instance="vm", **kwargs):
        return Scan(CONFIG, self.fx, instance, instance + "-latency",
                    check=lambda *_: None, wake=self.fx.wake).run(**kwargs)

    def open(self, number=1, task="TEST"):
        self.fx.open(number, opening(task, "marin", iso(self.fx.at)))
        self.assertIsNotNone(self.scan(dispatch=task + "/1")["dispatch"])

    def state(self, task="TEST"):
        return self.fx.read_ticket(task)

    def test_watcher_dead_never_passes(self):
        self.open()
        clock = FakeClock(0.0)
        observer = LatencyObserver(clock=clock)
        blocker = message("TEST", "marin", 1, "BLOCKED", "muse", needs="file",
                          payload="Access denied.")
        self.fx.publish(1, blocker)
        observer.birth(blocker["event_id"], wall=iso(self.fx.now()))
        # No scan runs after birth: the watcher never records an action mark.
        report = observer.classify(blocker["event_id"], {"muse", "maki"})
        self.assertEqual(report["classification"], "missing measurement")
        self.assertIsNone(report["action_seconds"])
        self.assertFalse(self.state()["closed"])
        self.assertNotIn(blocker["event_id"], self.state()["events"])

    def test_hung_watcher_fallback_delivers_within_bar(self):
        self.open()
        self.fx.minute(1)
        self.fx.publish(1, message("TEST", "marin", 1, "BLOCKED", "muse", needs="file",
                                   payload="Access denied."))
        self.scan("laptop")
        # vm keeps a heartbeat but never reads the obligation. laptop is the fallback.
        self.assertIn("vm", self.fx.files[f"{ROOT}/index.json"]["health"])
        self.fx.minute(6)
        self.scan("laptop")
        target, job = next(iter(self.state()["jobs"].items()))
        self.assertEqual(job["holder"], "maki")
        observer = LatencyObserver(clock=lambda: self.fx.now().timestamp())
        observer.birth(target, wall=iso(self.fx.now()))
        self.fx.minute(7)
        event = pickup("TEST", "maki", 1, "muse", target, self.state()["events"][target],
                       "Read the handoff and started the investigation.")
        self.fx.publish(1, event)
        self.scan("laptop")
        observer.action(target, "maki", wall=iso(self.fx.now()))
        report = observer.classify(target, {"maki"})
        self.assertEqual(report["action_seconds"], 60.0)
        self.assertEqual(report["classification"], "pass")

    def test_primary_path_cut_fallback_delivers(self):
        """Observer-level simulation: the primary scanner produces no mark."""
        clock = FakeClock(0.0)
        observer = LatencyObserver(clock=clock)
        observer.birth("TEST/1/cut", wall="2030-01-01T09:00:00Z")
        clock.seconds = 45.0
        observer.action("TEST/1/cut", "maki", wall="2030-01-01T09:00:45Z")
        report = observer.classify("TEST/1/cut", {"maki"})
        self.assertEqual(report["action_seconds"], 45.0)
        self.assertEqual(report["classification"], "pass")

    def test_wall_clock_skew_does_not_change_classification(self):
        for delta, expected in ((30.0, "pass"), (90.0, "late")):
            with self.subTest(delta=delta):
                clock = FakeClock(1000.0)
                observer = LatencyObserver(clock=clock)
                # One machine runs five minutes ahead, the other five behind.
                observer.birth("TEST/1/skew", wall="2030-01-01T09:05:00Z")
                clock.seconds = 1000.0 + delta
                observer.action("TEST/1/skew", "maki", wall="2030-01-01T08:50:00Z")
                report = observer.classify("TEST/1/skew", {"maki"})
                self.assertEqual(report["action_seconds"], delta)
                self.assertEqual(report["classification"], expected)
                marks = observer.marks["TEST/1/skew"]
                self.assertEqual(marks["birth"]["wall"], "2030-01-01T09:05:00Z")
                self.assertEqual(marks["action"]["wall"], "2030-01-01T08:50:00Z")

    def test_handler_absent_deputy_within_bar_and_wrong_actor(self):
        clock = FakeClock(0.0)
        observer = LatencyObserver(clock=clock)
        observer.birth("TEST/1/deputy", wall="2030-01-01T09:00:00Z")
        clock.seconds = 20.0
        observer.action("TEST/1/deputy", "maki", wall="2030-01-01T09:00:20Z")
        report = observer.classify("TEST/1/deputy", {"maki"})
        self.assertEqual(report["action_seconds"], 20.0)
        self.assertEqual(report["classification"], "pass")

        other = LatencyObserver(clock=FakeClock(0.0))
        other.birth("TEST/1/wrong", wall="2030-01-01T09:00:00Z")
        other.clock.seconds = 20.0
        other.action("TEST/1/wrong", "approver", wall="2030-01-01T09:00:20Z")
        wrong = other.classify("TEST/1/wrong", {"maki"})
        self.assertEqual(wrong["action_seconds"], 20.0)
        self.assertEqual(wrong["classification"], "late")

    def test_missing_observer_is_missing_measurement(self):
        observer = LatencyObserver(clock=FakeClock(0.0))
        report = observer.classify("TEST/1/absent", {"maki"})
        self.assertEqual(report["classification"], "missing measurement")
        self.assertIsNone(report["action_seconds"])
        self.assertIsNone(report["completion_seconds"])

    def test_both_machines_isolated_hold_then_reconnect(self):
        self.open()
        self.fx.minute(1)
        blocker = message("TEST", "marin", 1, "BLOCKED", "muse", needs="file",
                          payload="Access denied.")
        self.fx.publish(1, blocker)
        self.scan()
        observer = LatencyObserver(clock=lambda: self.fx.now().timestamp())
        observer.birth(blocker["event_id"], wall=iso(self.fx.now()))

        # Both machines isolated: no scan runs, the job stays open and held.
        self.fx.minute(6)
        state = self.state()
        self.assertFalse(state["closed"])
        self.assertIn(blocker["event_id"], state["jobs"])
        self.assertTrue(held({blocker["event_id"]: state}, "marin", when(iso(self.fx.now()))))
        self.assertEqual(observer.classify(blocker["event_id"], {"maki"})["classification"],
                         "missing measurement")

        # Reconnect: the resumed scan raises the hold and transfers the job.
        self.scan("laptop")
        state = self.state()
        target, job = next(iter(state["jobs"].items()))
        self.assertEqual(job["holder"], "maki")
        self.assertTrue(any(note["kind"] == "HOLD" for note in state["notices"].values()))
        self.fx.minute(7)
        event = pickup("TEST", "maki", 1, "muse", target, state["events"][target],
                       "Read the handoff and started the investigation.")
        self.fx.publish(1, event)
        self.scan("laptop")
        observer.action(target, "maki", wall=iso(self.fx.now()))
        report = observer.classify(target, {"maki"})
        self.assertEqual(report["action_seconds"], 360.0)
        self.assertEqual(report["classification"], "late")

    def test_healthy_case_raises_no_fleet_alarm(self):
        self.open()
        self.fx.minute(1)
        self.scan()
        alarm = any(item["alert"]["kind"] == "SCANNER_INCIDENT" for item in self.fx.wakes)
        clock = FakeClock(0.0)
        observer = LatencyObserver(clock=clock)
        observer.birth("TEST/1", wall=iso(self.fx.now()))
        clock.seconds = 30.0
        observer.action("TEST/1", "marin", wall=iso(self.fx.now()))
        report = observer.classify("TEST/1", {"marin"}, fleet_alarm=alarm)
        self.assertFalse(report["fleet_alarm"])
        self.assertEqual(report["action_seconds"], 30.0)
        self.assertEqual(report["classification"], "pass")


if __name__ == "__main__":
    unittest.main()
