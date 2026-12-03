#!/usr/bin/env python3
"""Run the CI check suite and write JUnit XML for the evidence gate.

Runs the rung3-ci consistency checks and the headless unit tests,
records one testcase per command in junit.xml at the repo root,
exits nonzero if any command fails. Stdlib only.
"""
import os
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

COMMANDS = [
    ("verify-list", ["python3", "rung3-ci/verify-list.py"]),
    ("check-key-hash", ["python3", "rung3-ci/check-key-hash.py"]),
    ("validate-ledger", ["python3", "rung3-ci/validate-ledger.py",
                         "rung3-run-log/R3-L1-grades.jsonl"]),
    ("test-focus", ["python3", "-m", "unittest", "tests.test_focus"]),
]


def main():
    suite = ET.Element("testsuite", name="ci-checks")
    failures = 0
    for name, cmd in COMMANDS:
        start = time.time()
        proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        elapsed = time.time() - start
        case = ET.SubElement(
            suite, "testcase", classname="ci", name=name,
            time=f"{elapsed:.3f}")
        out = (proc.stdout or "") + (proc.stderr or "")
        print(f"--- {name}: exit {proc.returncode}")
        print(out, end="" if out.endswith("\n") else "\n")
        if proc.returncode != 0:
            failures += 1
            failure = ET.SubElement(
                case, "failure",
                message=f"{name} exited {proc.returncode}")
            failure.text = out[-4000:]
    suite.set("tests", str(len(COMMANDS)))
    suite.set("failures", str(failures))
    suite.set("errors", "0")
    suites = ET.Element("testsuites")
    suites.append(suite)
    ET.ElementTree(suites).write(
        os.path.join(ROOT, "junit.xml"), xml_declaration=True,
        encoding="utf-8")
    print(f"run_tests_junit: {len(COMMANDS)} tests, {failures} failures")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
