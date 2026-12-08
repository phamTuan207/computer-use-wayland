"""Guard test for the endpoint naming rule, batch 12 task 3.

All fleet windows are Chromium profiles sharing CDP 127.0.0.1:9223
(Mei Default, Marin Profile 4, Morgiana Profile 5, since
2026-12-08), so a bare port, 'localhost', or host plus port with no
member name cannot say which profile a harness drives. The guard
fails any resolver that accepts such a spec. Generic Brave use is
unaffected; only fleet profiles moved.

Standalone: no browser, no network listener, no SSH. Pure stdlib.
Run: python3 -m unittest tests.test_endpoint_naming_guard -v
"""
import socket
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

from endpoint_names import (  # noqa: E402
    EndpointAmbiguityError,
    KNOWN_ENDPOINTS,
    naive_resolve,
    parse_endpoint_ref,
    resolve_endpoint,
)

MARIN_URL = 'http://127.0.0.1:9223'
MEI_URL = 'http://127.0.0.1:9223'


class TestCorrectResolver(unittest.TestCase):
    def test_marin_resolves_to_chromium_loopback(self):
        self.assertEqual(
            resolve_endpoint('marin', '127.0.0.1', 9223, 'marin'), MARIN_URL)

    def test_mei_resolves_to_chromium_loopback(self):
        self.assertEqual(
            resolve_endpoint('mei', '127.0.0.1', 9223, 'mei'),
            MEI_URL)

    def test_same_endpoint_profiles_differ_by_registry_row(self):
        self.assertEqual(KNOWN_ENDPOINTS['marin']['profile'], 'Profile 4')
        self.assertEqual(KNOWN_ENDPOINTS['morgiana']['profile'], 'Profile 5')
        self.assertEqual(KNOWN_ENDPOINTS['mei']['profile'], 'Default')

    def test_missing_browser_is_rejected(self):
        for bad in (None, '', 9223):
            with self.assertRaises(EndpointAmbiguityError):
                resolve_endpoint(bad, '::1', 9223, 'marin')

    def test_unknown_browser_is_rejected(self):
        with self.assertRaises(EndpointAmbiguityError):
            resolve_endpoint('zen', '127.0.0.1', 9223, 'marin')

    def test_localhost_host_is_rejected(self):
        for browser, host, owner in (('marin', 'localhost', 'marin'),
                                     ('mei', 'localhost', 'mei')):
            with self.assertRaises(EndpointAmbiguityError):
                resolve_endpoint(browser, host, 9223, owner)

    def test_uppercase_localhost_gets_the_localhost_message(self):
        with self.assertRaisesRegex(EndpointAmbiguityError, 'localhost'):
            resolve_endpoint('marin', 'LOCALHOST', 9223, 'marin')

    def test_ipv6_loopback_is_rejected(self):
        with self.assertRaises(EndpointAmbiguityError):
            resolve_endpoint('marin', '::1', 9223, 'marin')
        with self.assertRaises(EndpointAmbiguityError):
            resolve_endpoint('mei', '::1', 9223, 'mei')

    def test_missing_host_is_rejected(self):
        for bad in (None, ''):
            with self.assertRaises(EndpointAmbiguityError):
                resolve_endpoint('marin', bad, 9223, 'marin')

    def test_missing_port_is_rejected_no_silent_default(self):
        for bad in (None, '9223'):
            with self.assertRaises(EndpointAmbiguityError):
                resolve_endpoint('marin', '127.0.0.1', bad, 'marin')

    def test_wrong_port_is_rejected(self):
        with self.assertRaises(EndpointAmbiguityError):
            resolve_endpoint('marin', '127.0.0.1', 9224, 'marin')
        with self.assertRaises(EndpointAmbiguityError):
            resolve_endpoint('mei', '127.0.0.1', 9222, 'mei')

    def test_bad_port_range_is_rejected(self):
        for bad in (0, 65536, -1):
            with self.assertRaises(EndpointAmbiguityError):
                resolve_endpoint('marin', '127.0.0.1', bad, 'marin')

    def test_non_loopback_host_is_rejected(self):
        with self.assertRaises(EndpointAmbiguityError):
            resolve_endpoint('marin', '192.168.1.13', 9223, 'marin')

    def test_missing_owner_is_rejected(self):
        for bad in (None, ''):
            with self.assertRaises(EndpointAmbiguityError):
                resolve_endpoint('marin', '127.0.0.1', 9223, bad)

    def test_owner_mismatch_is_rejected(self):
        with self.assertRaises(EndpointAmbiguityError):
            resolve_endpoint('marin', '127.0.0.1', 9223, 'mei')
        with self.assertRaises(EndpointAmbiguityError):
            resolve_endpoint('mei', '127.0.0.1', 9223, 'marin')

    def test_registry_covers_fleet_profiles(self):
        self.assertEqual(set(KNOWN_ENDPOINTS), {'mei', 'marin', 'morgiana'})
        for row in KNOWN_ENDPOINTS.values():
            self.assertIn(row['host'], ('127.0.0.1', '::1'))
            self.assertEqual(row['port'], 9223)


class TestParseEndpointRef(unittest.TestCase):
    def test_bare_port_is_rejected(self):
        for bad in ('9223', ':9223', '9223/marin'):
            with self.assertRaises(EndpointAmbiguityError):
                parse_endpoint_ref(bad, 'marin')

    def test_localhost_forms_are_rejected(self):
        for bad in ('localhost:9223', 'http://localhost:9223',
                    'http://localhost', 'localhost'):
            with self.assertRaises(EndpointAmbiguityError):
                parse_endpoint_ref(bad, 'marin')

    def test_url_without_port_is_rejected(self):
        with self.assertRaises(EndpointAmbiguityError):
            parse_endpoint_ref('http://127.0.0.1', 'marin')
        with self.assertRaises(EndpointAmbiguityError):
            parse_endpoint_ref('http://127.0.0.1', 'mei')

    def test_url_without_browser_context_is_rejected(self):
        # A URL alone does not name a browser: no browser, no resolve.
        with self.assertRaises(EndpointAmbiguityError):
            parse_endpoint_ref('http://127.0.0.1:9223', None)
        with self.assertRaises(EndpointAmbiguityError):
            parse_endpoint_ref('http://127.0.0.1:9223', '')

    def test_ipv6_url_is_rejected(self):
        with self.assertRaises(EndpointAmbiguityError):
            parse_endpoint_ref('http://[::1]:9223', 'marin')
        with self.assertRaises(EndpointAmbiguityError):
            parse_endpoint_ref('http://[::1]:9223', 'mei')

    def test_non_http_scheme_is_rejected(self):
        with self.assertRaises(EndpointAmbiguityError):
            parse_endpoint_ref('ws://127.0.0.1:9223', 'marin')

    def test_userinfo_is_rejected(self):
        for bad in ('http://user:pass@127.0.0.1:9223',
                    'http://user@127.0.0.1:9223'):
            with self.assertRaises(EndpointAmbiguityError):
                parse_endpoint_ref(bad, 'marin')

    def test_path_query_fragment_are_rejected(self):
        for bad in ('http://127.0.0.1:9223/', 'http://127.0.0.1:9223/json/list',
                    'http://127.0.0.1:9223?x=1', 'http://127.0.0.1:9223#frag'):
            with self.assertRaises(EndpointAmbiguityError):
                parse_endpoint_ref(bad, 'marin')

    def test_unhashable_browser_raises_ambiguity_not_type_error(self):
        with self.assertRaises(EndpointAmbiguityError):
            parse_endpoint_ref('http://[::1]:9223', ['marin'])
        with self.assertRaises(EndpointAmbiguityError):
            parse_endpoint_ref('http://[::1]:9223', {'marin': 1})

    def test_out_of_range_port_says_out_of_range(self):
        with self.assertRaisesRegex(EndpointAmbiguityError,
                                    'out of range'):
            parse_endpoint_ref('http://127.0.0.1:99999', 'mei')

    def test_non_numeric_port_says_not_a_number(self):
        with self.assertRaisesRegex(EndpointAmbiguityError,
                                    'not a number'):
            parse_endpoint_ref('http://127.0.0.1:abc', 'mei')

    def test_non_loopback_url_is_rejected(self):
        with self.assertRaises(EndpointAmbiguityError):
            parse_endpoint_ref('http://192.168.1.13:9223', 'marin')

    def test_fully_qualified_refs_resolve(self):
        self.assertEqual(
            parse_endpoint_ref('http://127.0.0.1:9223', 'marin'), MARIN_URL)
        self.assertEqual(
            parse_endpoint_ref('http://127.0.0.1:9223', 'mei'),
            MEI_URL)


class TestNaiveResolverTrap(unittest.TestCase):
    """Failing-first evidence: the old behavior misroutes."""

    def test_bare_port_names_no_profile(self):
        got = naive_resolve('9223', browser='marin')
        self.assertEqual(got, MEI_URL)

    def test_localhost_answer_depends_on_the_resolver(self):
        # Order-independent: localhost maps to two families on every
        # machine (both answers are present here), and the naive
        # resolver picks one of them. On a machine with IPv4-first
        # resolution the naive answer would coincide with the OS
        # answer by luck, which is exactly why localhost must be
        # banned rather than resolved: the answer depends on the
        # resolver, not on the reference.
        answers = {a[4][0] for a in socket.getaddrinfo(
            'localhost', 9223, 0, socket.SOCK_STREAM)}
        self.assertIn('::1', answers)
        self.assertIn('127.0.0.1', answers)
        got = naive_resolve('localhost:9223')
        self.assertEqual(got, 'http://127.0.0.1:9223')
        self.assertNotEqual(got, 'http://[::1]:9223')

    def test_naive_ignores_the_browser_name(self):
        self.assertEqual(naive_resolve('9223', browser='marin'),
                         naive_resolve('9223', browser='mei'))

    def test_naive_accepts_a_missing_port(self):
        self.assertEqual(naive_resolve('http://127.0.0.1', browser='marin'),
                         'http://127.0.0.1:9223')


class TestGuardCatchesNaive(unittest.TestCase):
    """The guard would fail a harness wired to the naive resolver."""

    AMBIGUOUS_SPECS = [
        ('9223', 'marin'),
        (':9223', 'marin'),
        ('localhost:9223', 'marin'),
        ('http://localhost:9223', 'marin'),
        ('http://localhost:9223', 'mei'),
        ('http://127.0.0.1', 'mei'),
        ('http://127.0.0.1', 'marin'),
        ('http://[::1]:9223', 'marin'),
        ('http://[::1]:9223', 'mei'),
    ]

    def test_guard_rejects_every_ambiguous_spec(self):
        for text, browser in self.AMBIGUOUS_SPECS:
            with self.assertRaises(EndpointAmbiguityError, msg=text):
                parse_endpoint_ref(text, browser)

    def test_naive_lets_every_ambiguous_spec_through(self):
        # If any of these raised, the naive resolver would already
        # be guarded. It lets all 9 through, so the guard is what
        # stands between a bare '9223' and the wrong browser.
        let_through = 0
        for text, browser in self.AMBIGUOUS_SPECS:
            try:
                naive_resolve(text, browser=browser)
                let_through += 1
            except EndpointAmbiguityError:
                pass
        self.assertEqual(let_through, len(self.AMBIGUOUS_SPECS))


if __name__ == '__main__':
    unittest.main()
