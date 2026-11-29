#!/usr/bin/env python3
"""DO-6 pilot runner. Live browser commands are for the dedicated profile only."""
import argparse
from datetime import datetime
import json
import math
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from zen_dom import ZenDomError, ZenSession  # noqa: E402

LOCAL_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
DEFAULT_MARIONETTE_PORT = int(os.environ.get("DO6_MARIONETTE_PORT", "2829"))
WAIT_BUDGET_S = 5.0
NAVIGATION_BUDGET_S = 10.0
MATRIX_DELAYS = (0, 400, 1200)
MATRIX_CONTAINERS = ("shadow", "iframe")
REPS = 2
SETTLE_REPS = 5
WRONGMATCH_COUNT = 12
WRONGMATCH_PER_CASE = 5
WRONGMATCH_THRESHOLD = 0.05
WILSON_Z_95 = 1.959963984540054


def wall_now():
    return datetime.now(LOCAL_TZ).isoformat(timespec="milliseconds")


def elapsed_ms(started):
    return round((time.perf_counter() - started) * 1000, 1)


def exception_reason(exc):
    message = str(exc)
    message = re.sub(r"(?<![A-Za-z0-9])/(?:home|mnt|media)/[^\s,;]+", "<path>", message)
    return f"{type(exc).__name__}: {message}"[:500]


def prepare_log(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("", encoding="utf-8")


def write_row(path, row):
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n")


def session_context(port):
    return ZenSession(marionette_port=port)


def fixture_url(base, filename, query=None):
    parts = urlsplit(base)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ValueError("--base must be an http or https URL")
    url = urljoin(base.rstrip("/") + "/", filename)
    if query is not None:
        url += "?" + query
    return url


def navigate(session, url):
    session.evaluate("window.location.href = arguments[0]; return true", [url])
    deadline = time.monotonic() + NAVIGATION_BUDGET_S
    last_url = None
    last_state = None
    while time.monotonic() < deadline:
        last_url = session.evaluate("return location.href")
        if last_url == url:
            last_state = session.evaluate("return document.readyState")
            if last_state == "complete":
                return
        time.sleep(0.05)
    raise ZenDomError(
        f"navigation timed out: url={last_url!r}, readyState={last_state!r}")


def report_reason(report):
    if report is None:
        return "locate_confirmed found no matching element"
    problems = []
    for field, label in (("visible", "not_visible"),
                         ("interactive", "not_interactive"),
                         ("uncovered", "covered"),
                         ("stable", "unstable"),
                         ("unique", "ambiguous")):
        if not report.get(field):
            problems.append(label)
    return ", ".join(problems) or "confirmed"


def matrix_cells():
    for container in MATRIX_CONTAINERS:
        for delay in MATRIX_DELAYS:
            for rep in range(1, REPS + 1):
                yield container, delay, rep


def matrix_row(session, base, container, delay, rep):
    start_wall = wall_now()
    started = time.perf_counter()
    url = fixture_url(base, f"{container}-wait.html", f"delay={delay}")
    tried = [f"navigate to local {container} fixture at {delay} ms delay"]
    report = None
    error = None
    try:
        navigate(session, url)
        tried.append("locate_confirmed('#do6-target') until its 5 second budget")
        wait_started = time.monotonic()
        deadline = wait_started + WAIT_BUDGET_S
        while time.monotonic() < deadline:
            report = session.locate_confirmed("#do6-target")
            if (report and report.get("visible") and report.get("interactive")
                    and report.get("uncovered") and report.get("stable")
                    and report.get("unique")):
                break
            time.sleep(0.05)
        passed = bool(report and report.get("visible")
                      and report.get("interactive") and report.get("uncovered")
                      and report.get("stable") and report.get("unique"))
        reason = "target confirmed" if passed else report_reason(report)
        if not passed:
            reason = f"{reason}; locate wait timed out after {elapsed_ms(wait_started)} ms"
    except Exception as exc:
        passed = False
        error = exception_reason(exc)
        reason = error
    return {
        "kind": "matrix", "wall_start": start_wall, "wall_end": wall_now(),
        "elapsed_ms": elapsed_ms(started), "container": container,
        "delay_ms": delay, "rep": rep, "result": "pass" if passed else "fail",
        "reason": reason, "reasoning": reason,
        "rect": report.get("rect") if report else None,
        "tried": tried, "decision": "pass" if passed else "fail",
        "fail": not passed,
        "fix": None, "error": error,
    }


def run_matrix(args):
    out = Path(args.out)
    prepare_log(out)
    cells = list(matrix_cells())
    try:
        with session_context(args.marionette_port) as session:
            for container, delay, rep in cells:
                write_row(out, matrix_row(session, args.base, container, delay, rep))
    except Exception as exc:
        reason = exception_reason(exc)
        for container, delay, rep in cells:
            write_row(out, {
                "kind": "matrix", "wall_start": wall_now(), "wall_end": wall_now(),
                "elapsed_ms": 0.0, "container": container, "delay_ms": delay,
                "rep": rep, "result": "fail", "reason": reason,
                "reasoning": reason, "fail": True, "rect": None,
                "tried": ["attach to the dedicated test profile"],
                "decision": "fail closed", "fix": None, "error": reason,
            })


def css_name_selector(name):
    return f"button[aria-label={json.dumps(name, ensure_ascii=False)}]"


def read_resolved_id_and_hit(session, selector, center):
    resolved_id = session.evaluate(
        "const e = document.querySelector(arguments[0]); return e ? e.id : null",
        [selector])
    hit_id = None
    if center:
        hit_id = session.evaluate(
            "const e = document.elementFromPoint(arguments[0], arguments[1]);"
            "const b = e && e.closest('button'); return b ? b.id : null",
            [center["x"], center["y"]])
    return resolved_id, hit_id


def is_refusal(report):
    if not report:
        return None, None
    if not report.get("visible"):
        return "not_visible", {"not_visible": True}
    if not report.get("stable"):
        return "unstable", {"unstable": True}
    if not report.get("uncovered"):
        return "covered", {"covered": True}
    return None, None


def wrongmatch_row(session, test_case, control, navigation_error=None):
    start_wall = wall_now()
    started = time.perf_counter()
    name = control["name"]
    intended_id = control["id"]
    selector = css_name_selector(name)
    report = None
    resolved_id = None
    hit_id = None
    refusal_evidence = None
    tried = [f"locate_confirmed role=button name={name!r}"]
    if navigation_error:
        verdict = "wrong_match"
        reason = navigation_error
    else:
        try:
            report = session.locate_confirmed(selector)
            center = None
            if report and report.get("rect"):
                rect = report["rect"]
                center = {"x": rect["x"] + rect["width"] / 2,
                          "y": rect["y"] + rect["height"] / 2}
                resolved_id, hit_id = read_resolved_id_and_hit(session, selector, center)
            refusal, refusal_evidence = is_refusal(report)
            if refusal:
                verdict = "refused_correct"
                reason = refusal
            elif not report:
                verdict = "wrong_match"
                reason = "present fixture control was not resolved"
            elif not report.get("unique"):
                verdict = "wrong_match"
                reason = "accessible name resolved ambiguously"
            elif not report.get("interactive"):
                verdict = "wrong_match"
                reason = "resolved element is not enabled"
            elif resolved_id != intended_id:
                verdict = "wrong_match"
                reason = f"resolved id {resolved_id!r} differs from intended id"
            elif hit_id != intended_id:
                verdict = "wrong_match"
                reason = f"rect center hits {hit_id!r}, not the intended control"
            else:
                verdict = "match"
                reason = "resolved id and rect-center hit match intended id"
        except Exception as exc:
            verdict = "wrong_match"
            reason = exception_reason(exc)
    rect = report.get("rect") if report else None
    center = ({"x": rect["x"] + rect["width"] / 2,
               "y": rect["y"] + rect["height"] / 2} if rect else None)
    return {
        "kind": "wrongmatch", "wall_start": start_wall, "wall_end": wall_now(),
        "elapsed_ms": elapsed_ms(started), "case_id": test_case["id"],
        "intended_id": intended_id, "role": "button", "accessible_name": name,
        "resolved_id": resolved_id, "rect_center": center,
        "hit_control_id": hit_id, "verdict": verdict, "reason": reason,
        "reasoning": reason, "result": verdict, "fail": verdict == "wrong_match",
        "refusal_evidence": refusal_evidence, "tried": tried,
        "decision": verdict, "fix": None,
    }


def load_wrongmatch_cases():
    path = ROOT / "tests" / "do6" / "wrongmatch-cases.json"
    cases = json.loads(path.read_text(encoding="utf-8"))
    if len(cases) != WRONGMATCH_COUNT or any(
            len(case.get("controls", [])) != WRONGMATCH_PER_CASE for case in cases):
        raise ValueError("wrongmatch fixture data must contain exactly 12 cases x 5 controls")
    return cases


def run_wrongmatch(args):
    out = Path(args.out)
    prepare_log(out)
    cases = load_wrongmatch_cases()
    try:
        with session_context(args.marionette_port) as session:
            for test_case in cases:
                url = fixture_url(args.base, f"wrongmatch-{test_case['id']}.html")
                navigation_error = None
                try:
                    navigate(session, url)
                except Exception as exc:
                    navigation_error = exception_reason(exc)
                for control in test_case["controls"]:
                    write_row(out, wrongmatch_row(
                        session, test_case, control, navigation_error))
    except Exception as exc:
        reason = exception_reason(exc)
        for test_case in cases:
            for control in test_case["controls"]:
                write_row(out, wrongmatch_row(None, test_case, control, reason))


def settle_row(session, rep, prior_rect=None, attach_error=None):
    start_wall = wall_now()
    started = time.perf_counter()
    viewport = {"result": "fail", "reads": None, "settled_moz": None}
    locate = {"result": "fail", "reads": 2, "rect": None}
    reasons = []
    tried = []
    if attach_error:
        reasons.append(attach_error)
    else:
        tab_restored = False
        try:
            handles = session._wd(
                "GET", f"/session/{session.session}/window/handles")["value"]
            current = session.current_handle()
            other = next((handle for handle in handles if handle != current), None)
            if other is None:
                raise ZenDomError("settle requires two tabs in the dedicated test profile")
            tried.append("activate another tab, then restore the original tab")
            session.switch_to_handle(other)
            session.switch_to_handle(current)
            if session.current_handle() != current:
                raise ZenDomError("tab activation did not restore the original tab")
            tab_restored = True
            window_origin = session.live_window_origin()
            metrics = session.evaluate(
                "return [window.outerWidth, window.outerHeight]")
            if window_origin is None:
                raise ZenDomError("could not read the active dedicated Zen window origin")
            session.viewport_origin(window_origin, metrics)
            settle = getattr(session, "last_viewport_settle", None) or {}
            elapsed = settle.get("elapsed_ms")
            viewport = {
                "result": "pass" if elapsed is not None and elapsed <= 2000 else "fail",
                "reads": settle.get("reads"), "settled_moz": settle.get("settled_moz"),
                "elapsed_ms": elapsed,
            }
            if viewport["result"] != "pass":
                reasons.append("viewport_origin settle exceeded 2000 ms or was not recorded")
        except Exception as exc:
            reasons.append(exception_reason(exc))
        try:
            if not tab_restored:
                raise ZenDomError("locate check skipped because tab restore was not confirmed")
            tried.append("locate_confirmed('#do6-target') on the static fixture")
            report = session.locate_confirmed("#do6-target")
            rect = report.get("rect") if report else None
            stable_across_reps = bool(rect and prior_rect and all(
                abs(rect[key] - prior_rect[key]) <= 0.5
                for key in ("x", "y", "width", "height"))) if rep > 1 else bool(rect)
            passed = bool(report and report.get("visible") and report.get("interactive")
                          and report.get("uncovered") and report.get("stable")
                          and report.get("unique") and stable_across_reps)
            locate = {
                "result": "pass" if passed else "fail", "reads": 2,
                "rect": rect, "stable": bool(report and report.get("stable")),
                "stable_across_reps": stable_across_reps,
            }
            if not passed:
                reasons.append("locate_confirmed stability failed: " + report_reason(report))
        except Exception as exc:
            reasons.append(exception_reason(exc))
    if attach_error:
        tried.append("attach to the dedicated test profile")
    return {
        "kind": "settle", "wall_start": start_wall, "wall_end": wall_now(),
        "elapsed_ms": elapsed_ms(started), "rep": rep,
        "viewport_origin": viewport, "locate_confirmed": locate,
        "result": "pass" if viewport["result"] == "pass" and locate["result"] == "pass" else "fail",
        "reason": "; ".join(reasons) if reasons else "both settling regressions passed",
        "reasoning": "; ".join(reasons) if reasons else "both settling regressions passed",
        "tried": tried,
        "fail": viewport["result"] != "pass" or locate["result"] != "pass",
        "decision": {"viewport_origin": viewport["result"],
                     "locate_confirmed": locate["result"]},
        "fix": None,
    }


def run_settle(args):
    out = Path(args.out)
    prepare_log(out)
    prior_rect = None
    try:
        with session_context(args.marionette_port) as session:
            for rep in range(1, SETTLE_REPS + 1):
                row = settle_row(session, rep, prior_rect)
                write_row(out, row)
                prior_rect = row["locate_confirmed"].get("rect") or prior_rect
    except Exception as exc:
        reason = exception_reason(exc)
        for rep in range(1, SETTLE_REPS + 1):
            write_row(out, settle_row(None, rep, attach_error=reason))


def wilson_interval(k, n):
    if isinstance(k, bool) or isinstance(n, bool) or not isinstance(k, int) or not isinstance(n, int):
        raise TypeError("k and n must be integers")
    if n <= 0 or k < 0 or k > n:
        raise ValueError("Wilson interval requires 0 <= k <= n and n > 0")
    z2 = WILSON_Z_95 ** 2
    rate = k / n
    denominator = 1 + z2 / n
    center = (rate + z2 / (2 * n)) / denominator
    margin = WILSON_Z_95 * math.sqrt(rate * (1 - rate) / n + z2 / (4 * n * n)) / denominator
    return max(0.0, center - margin), min(1.0, center + margin)


def recompute_rows(rows):
    matrix = [row for row in rows if row.get("kind") == "matrix"]
    wrongmatch = [row for row in rows if row.get("kind") == "wrongmatch"]
    settle = [row for row in rows if row.get("kind") == "settle"]
    valid_refusals = sum(
        row.get("verdict") == "refused_correct"
        and isinstance(row.get("refusal_evidence"), dict)
        and any(row["refusal_evidence"].get(key) is True
                for key in ("covered", "unstable", "not_visible"))
        for row in wrongmatch)
    denominator = len(wrongmatch) - valid_refusals
    wrong = sum(row.get("verdict") != "match"
                and not (row.get("verdict") == "refused_correct"
                         and isinstance(row.get("refusal_evidence"), dict)
                         and any(row["refusal_evidence"].get(key) is True
                                 for key in ("covered", "unstable", "not_visible")))
                for row in wrongmatch)
    interval = wilson_interval(wrong, denominator) if denominator else None
    viewport_rows = [row.get("viewport_origin", {}).get("result") for row in settle]
    locate_rows = [row.get("locate_confirmed", {}).get("result") for row in settle]
    return {
        "matrix": {"pass": sum(row.get("result") == "pass" for row in matrix),
                   "fail": len(matrix) - sum(row.get("result") == "pass" for row in matrix),
                   "cells": len(matrix)},
        "wrongmatch": {
            "k": wrong, "N": denominator,
            "refused_correct": valid_refusals,
            "rate": wrong / denominator if denominator else None,
            "wilson_95": ({"lower": interval[0], "upper": interval[1]}
                          if interval else None),
            "threshold": WRONGMATCH_THRESHOLD,
        },
        "settle": {
            "viewport_origin": {"pass": viewport_rows.count("pass"),
                                "fail": len(settle) - viewport_rows.count("pass")},
            "locate_confirmed": {"pass": locate_rows.count("pass"),
                                 "fail": len(settle) - locate_rows.count("pass")},
            "reps": len(settle),
        },
    }


def read_jsonl(paths):
    rows = []
    for path in paths:
        with Path(path).open(encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"{path}:{line_number}: invalid JSON: {exc}") from exc
                if not isinstance(row, dict):
                    raise ValueError(f"{path}:{line_number}: JSON row must be an object")
                rows.append(row)
    return rows


def make_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--marionette-port", type=int, default=DEFAULT_MARIONETTE_PORT,
        help="dedicated-profile Marionette port (default: %(default)s, never owner port 2828)")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="serve local fixture files")
    serve.add_argument("--port", type=int, required=True)
    serve.add_argument("--dir", default="tests/do6")
    matrix = commands.add_parser("matrix", help="run the 12 wait fixture cells")
    matrix.add_argument("--base", required=True)
    matrix.add_argument("--out", required=True)
    wrongmatch = commands.add_parser("wrongmatch", help="run all 60 held-out controls")
    wrongmatch.add_argument("--base", required=True)
    wrongmatch.add_argument("--out", required=True)
    settle = commands.add_parser("settle", help="run five settling reps on the current static fixture")
    settle.add_argument("--out", required=True)
    recompute = commands.add_parser("recompute", help="summarize raw JSONL logs")
    recompute.add_argument("--in", dest="inputs", nargs="+", required=True)
    return parser


def main(argv=None):
    parser = make_parser()
    args = parser.parse_args(argv)
    if (args.command in ("matrix", "wrongmatch", "settle")
            and args.marionette_port == 2828):
        parser.error("port 2828 is the owner-profile default; use the dedicated test profile port")
    if args.command == "serve":
        directory = Path(args.dir).resolve()
        if not directory.is_dir():
            raise SystemExit(f"fixture directory does not exist: {directory}")
        handler = lambda *values, **kwargs: SimpleHTTPRequestHandler(
            *values, directory=str(directory), **kwargs)
        server = ThreadingHTTPServer(("127.0.0.1", args.port), handler)
        print(f"serving {directory} at http://127.0.0.1:{args.port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
        return 0
    if args.command == "matrix":
        run_matrix(args)
        return 0
    if args.command == "wrongmatch":
        run_wrongmatch(args)
        return 0
    if args.command == "settle":
        run_settle(args)
        return 0
    print(json.dumps(recompute_rows(read_jsonl(args.inputs)), sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
