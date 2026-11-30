#!/usr/bin/env python3
"""Unit tests for pii-scan.py person-framing patterns.

Run: python3 rung3-ci/test-pii-scan.py
"""
import importlib.util
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location(
    "pii_scan", os.path.join(HERE, "pii-scan.py"))
ps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ps)


def scan_text(text):
    with tempfile.NamedTemporaryFile(
            "w", suffix=".md", delete=False) as fh:
        fh.write(text)
        path = fh.name
    try:
        return ps.scan_file(path)
    finally:
        os.unlink(path)


class PersonFramingTests(unittest.TestCase):
    def test_owner_verb_flagged(self):
        hits = scan_text("The owner ordered a rerun of the suite.\n")
        self.assertTrue(any(r == "person-framing" for _l, r, _m in hits))

    def test_owner_noun_flagged(self):
        hits = scan_text("This waits on owner approval before landing.\n")
        self.assertTrue(any(r == "person-framing" for _l, r, _m in hits))

    def test_technical_owner_not_flagged(self):
        hits = scan_text(
            "One session owner per browser; ownership is released in a "
            "finally block.\n")
        self.assertFalse(any(r == "person-framing" for _l, r, _m in hits))

    def test_user_verb_flagged(self):
        hits = scan_text("The user asked for a rerun of the suite.\n")
        self.assertTrue(any(r == "person-framing" for _l, r, _m in hits))

    def test_user_technical_not_flagged(self):
        hits = scan_text(
            "The user session starts the service; user interface text "
            "stays unchanged.\n")
        self.assertFalse(any(r == "person-framing" for _l, r, _m in hits))

    def test_scanner_skips_itself(self):
        self.assertEqual(ps.scan_file(os.path.join(HERE, "pii-scan.py")), [])


if __name__ == "__main__":
    unittest.main()
