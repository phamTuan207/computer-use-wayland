import io
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import cu


class ConfigErrorsPreflightTests(unittest.TestCase):
    def test_nonempty_configerrors_warns_and_returns_text(self):
        output = io.StringIO()
        with patch.object(cu, 'run', return_value='bad.conf:10: invalid setting\n'), \
                patch.object(cu.sys, 'stderr', output):
            result = cu.configerrors_preflight({})
        self.assertEqual(result, 'bad.conf:10: invalid setting')
        self.assertIn('WARNING', output.getvalue())
        self.assertIn('bad.conf:10: invalid setting', output.getvalue())

    def test_empty_configerrors_does_not_warn(self):
        output = io.StringIO()
        with patch.object(cu, 'run', return_value='\n'), \
                patch.object(cu.sys, 'stderr', output):
            self.assertEqual(cu.configerrors_preflight({}), '')
        self.assertEqual(output.getvalue(), '')

    def test_configerrors_probe_failure_is_silent_and_nonblocking(self):
        output = io.StringIO()
        with patch.object(cu, 'run', side_effect=OSError('hyprctl unavailable')), \
                patch.object(cu.sys, 'stderr', output):
            self.assertEqual(cu.configerrors_preflight({}), '')
        self.assertEqual(output.getvalue(), '')


if __name__ == '__main__':
    unittest.main()
