"""Seeded proof for end-to-end latency measurement in the delivery rehearsal."""

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/delivery"))
from core import ROOT, held, iso, when  # noqa: E402
from rehearse import (CONFIG, Fixture, LatencyObserver, message, opening, pickup,  # noqa: E402
                      run_case)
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
        observer = LatencyObserver(clock=self.fx.monotonic)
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

    def test_hung_watcher_fallback_delivers_late(self):
        self.open()
        self.fx.minute(1)
        blocker = message("TEST", "marin", 1, "BLOCKED", "muse", needs="file",
                          payload="Access denied.")
        self.fx.publish(1, blocker)
        observer = LatencyObserver(clock=self.fx.monotonic)
        observer.birth(blocker["event_id"], wall=iso(self.fx.now()))
        self.scan("laptop")
        # vm keeps a heartbeat but never reads the obligation. laptop is the fallback.
        self.assertIn("vm", self.fx.files[f"{ROOT}/index.json"]["health"])
        self.fx.minute(6)
        self.scan("laptop")
        target, job = next(iter(self.state()["jobs"].items()))
        self.assertEqual(target, blocker["event_id"])
        self.assertEqual(job["holder"], "maki")
        self.fx.minute(7)
        event = pickup("TEST", "maki", 1, "muse", target, self.state()["events"][target],
                       "Read the handoff and started the investigation.")
        self.fx.publish(1, event)
        self.scan("laptop")
        observer.action(target, "maki", wall=iso(self.fx.now()))
        report = observer.classify(target, {"maki"})
        self.assertEqual(report["action_seconds"], 360.0)
        self.assertEqual(report["classification"], "late")

    def test_observer_primary_cut_simulation(self):
        """Observer-level simulation: the primary scanner produces no mark."""
        clock = FakeClock(0.0)
        observer = LatencyObserver(clock=clock)
        observer.birth("TEST/1/cut", wall="2030-01-01T09:00:00Z")
        clock.seconds = 45.0
        observer.action("TEST/1/cut", "maki", wall="2030-01-01T09:00:45Z")
        report = observer.classify("TEST/1/cut", {"maki"})
        self.assertEqual(report["action_seconds"], 45.0)
        self.assertEqual(report["classification"], "pass")

    def test_primary_cut_fallback_transfers_and_measures_late(self):
        """Real Fixture plus Scan: vm stops after publish, laptop carries the deadline."""
        self.open()
        self.fx.minute(1)
        blocker = message("TEST", "marin", 1, "BLOCKED", "muse", needs="file",
                          payload="Access denied.")
        self.fx.publish(1, blocker)
        observer = LatencyObserver(clock=self.fx.monotonic)
        observer.birth(blocker["event_id"], wall=iso(self.fx.now()))
        # The primary vm never scans again; only the laptop fallback sees the report.
        self.fx.minute(6)
        self.scan("laptop")
        state = self.state()
        target, job = next(iter(state["jobs"].items()))
        self.assertEqual(target, blocker["event_id"])
        self.assertEqual(job["holder"], "maki")
        self.assertTrue(any(note["kind"] == "HOLD" for note in state["notices"].values()))
        self.fx.minute(7)
        event = pickup("TEST", "maki", 1, "muse", target, state["events"][target],
                       "Read the handoff and started the investigation.")
        self.fx.publish(1, event)
        self.scan("laptop")
        self.assertIn(event["event_id"], self.state()["events"])
        observer.action(target, "maki", wall=iso(self.fx.now()))
        report = observer.classify(target, {"maki"})
        self.assertEqual(report["action_seconds"], 360.0)
        self.assertEqual(report["classification"], "late")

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

    def test_fixture_wall_skew_does_not_change_monotonic_elapsed(self):
        observer = LatencyObserver(clock=self.fx.monotonic)
        self.fx.minute(1)
        observer.birth("TEST/1/fixture-skew", wall=iso(self.fx.now()))
        self.fx.minute(2)
        observer.action("TEST/1/fixture-skew", "maki", wall=iso(self.fx.now()))
        baseline = observer.classify("TEST/1/fixture-skew", {"maki"})
        self.assertEqual(baseline["action_seconds"], 60.0)
        self.assertEqual(baseline["classification"], "pass")
        # Mutate only the wall time; the simulated counter does not move.
        monotonic = self.fx.monotonic()
        self.fx.at = when("2030-01-01T15:00:00Z")
        self.assertEqual(self.fx.monotonic(), monotonic)
        same = observer.classify("TEST/1/fixture-skew", {"maki"})
        self.assertEqual(same["action_seconds"], 60.0)
        self.assertEqual(same["classification"], "pass")
        # Advancing simulated minutes advances the measured elapsed time.
        observer.birth("TEST/1/fixture-skew-2", wall=iso(self.fx.now()))
        self.fx.minute(5)
        observer.action("TEST/1/fixture-skew-2", "maki", wall=iso(self.fx.now()))
        moved = observer.classify("TEST/1/fixture-skew-2", {"maki"})
        self.assertEqual(moved["action_seconds"], 180.0)
        self.assertEqual(moved["classification"], "late")
        # The counter never moves backwards, even if wall minutes repeat.
        before = self.fx.monotonic()
        self.fx.minute(1)
        self.assertEqual(self.fx.monotonic(), before)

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
        observer = LatencyObserver(clock=self.fx.monotonic)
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

    def test_fleet_alarm_marks_late_even_within_bar(self):
        clock = FakeClock(0.0)
        observer = LatencyObserver(clock=clock)
        observer.birth("TEST/1/alarm", wall="2030-01-01T09:00:00Z")
        clock.seconds = 30.0
        observer.action("TEST/1/alarm", "maki", wall="2030-01-01T09:00:30Z")
        report = observer.classify("TEST/1/alarm", {"maki"}, fleet_alarm=True)
        self.assertEqual(report["action_seconds"], 30.0)
        self.assertTrue(report["fleet_alarm"])
        self.assertEqual(report["classification"], "late")

    def test_negative_elapsed_is_missing_measurement(self):
        clock = FakeClock(100.0)
        observer = LatencyObserver(clock=clock)
        observer.birth("TEST/1/negative", wall="2030-01-01T09:00:00Z")
        clock.seconds = 50.0
        observer.action("TEST/1/negative", "maki", wall="2030-01-01T08:59:10Z")
        report = observer.classify("TEST/1/negative", {"maki"})
        self.assertEqual(report["classification"], "missing measurement")
        self.assertIsNone(report["action_seconds"])

        other = LatencyObserver(clock=FakeClock(100.0))
        other.birth("TEST/1/negative-complete", wall="2030-01-01T09:00:00Z")
        other.clock.seconds = 150.0
        other.action("TEST/1/negative-complete", "maki", wall="2030-01-01T09:00:50Z")
        other.clock.seconds = 90.0
        other.complete("TEST/1/negative-complete", wall="2030-01-01T08:59:30Z")
        report = other.classify("TEST/1/negative-complete", {"maki"})
        self.assertEqual(report["classification"], "missing measurement")
        self.assertIsNone(report["completion_seconds"])

    def test_first_action_mark_wins(self):
        clock = FakeClock(0.0)
        observer = LatencyObserver(clock=clock)
        birth = observer.birth("TEST/1/duplicate", wall="2030-01-01T09:00:00Z")
        self.assertEqual(birth["at"], 0.0)
        clock.seconds = 10.0
        first = observer.action("TEST/1/duplicate", "maki", wall="2030-01-01T09:00:10Z")
        clock.seconds = 100.0
        second = observer.action("TEST/1/duplicate", "maki", wall="2030-01-01T09:01:40Z")
        self.assertEqual(first, second)
        self.assertEqual(first["at"], 10.0)
        self.assertEqual(observer.birth("TEST/1/duplicate", wall="2030-01-01T09:05:00Z")["at"], 0.0)
        clock.seconds = 20.0
        done = observer.complete("TEST/1/duplicate", wall="2030-01-01T09:00:20Z")
        clock.seconds = 200.0
        self.assertEqual(observer.complete("TEST/1/duplicate", wall="2030-01-01T09:03:20Z"),
                         done)
        self.assertEqual(done["at"], 20.0)
        report = observer.classify("TEST/1/duplicate", {"maki"})
        self.assertEqual(report["action_seconds"], 10.0)
        self.assertEqual(report["classification"], "pass")

    def test_rehearsal_verdict_follows_latency_classification(self):
        with TemporaryDirectory() as folder:
            f01 = run_case("F01", Path(folder), ["python3", "-B", "rehearse.py"])
            f02 = run_case("F02", Path(folder), ["python3", "-B", "rehearse.py"])
        self.assertEqual(f01["latency"]["classification"], "late")
        self.assertEqual(f01["verdict"], "FAIL")
        self.assertEqual(f02["latency"]["classification"], "pass")
        self.assertEqual(f02["verdict"], "PASS")


if __name__ == "__main__":
    unittest.main()
