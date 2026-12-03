"""Regression tests for GitHub.verify() bot identity via GraphQL viewer.

The scanner verifies its bot identity without GET /user (installation
tokens cannot call it). verify() POSTs GraphQL viewer { login
databaseId } with the scan credential, confirms the login against
GET /users/{login}, and refuses any mismatch. Live cases mint a real
installation token at test time; mock cases stub request().

Run on the laptop (the .pem files and live config must never be
copied to the VM):
  cd scripts/delivery
  DELIVERY_CONFIG=/home/james/delivery-live-config/config.json \
  DELIVERY_REQUIRE_LIVE=1 python3 -B -m unittest -v test_github_verify

Exit 0 means all pass. With DELIVERY_REQUIRE_LIVE=1 a skipped live
case fails the run. Tokens live only in local variables, are passed
via GH_TOKEN immediately before construction, and the GH_TOKEN
environment variable is restored or removed in a finally block.
Never printed, logged, or written to a file.
"""
import base64
import json
import os
import subprocess
import sys
import time
import unittest
import urllib.request
from datetime import datetime, timezone
from email.utils import formatdate

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from github import GitHub, Unavailable

CONFIG_PATH = os.environ.get(
    "DELIVERY_CONFIG", "/home/james/delivery-live-config/config.json")
REQUIRE_LIVE = os.environ.get("DELIVERY_REQUIRE_LIVE") == "1"

APPS = {
    "vm": {
        "app_id": int(os.environ.get("SCANNER_VM_APP_ID", "6046607")),
        "installation_id": int(os.environ.get(
            "SCANNER_VM_INSTALLATION_ID", "188742355")),
        "pem": os.environ.get(
            "SCANNER_VM_PEM",
            "/home/james/delivery-live-config/apps/maestro-scanner-vm.pem"),
        "bot_id": 364539635,
        "login": "maestro-scanner-vm[bot]",
    },
    "laptop": {
        "app_id": int(os.environ.get("SCANNER_LAPTOP_APP_ID", "6046634")),
        "installation_id": int(os.environ.get(
            "SCANNER_LAPTOP_INSTALLATION_ID", "188742784")),
        "pem": os.environ.get(
            "SCANNER_LAPTOP_PEM",
            "/home/james/delivery-live-config/apps/maestro-scanner-laptop.pem"),
        "bot_id": 364540069,
        "login": "maestro-scanner-laptop[bot]",
    },
}


def b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def mint_installation_token(app_id, installation_id, pem_path):
    """Mint a 1-hour installation access token from the App .pem."""
    with open(pem_path, "rb") as f:
        key = serialization.load_pem_private_key(f.read(), None)
    now = int(time.time())
    h = b64u(json.dumps({"alg": "RS256", "typ": "JWT"},
                        separators=(",", ":")).encode())
    p = b64u(json.dumps({"iat": now - 60, "exp": now + 600,
                         "iss": str(app_id)},
                        separators=(",", ":")).encode())
    msg = (h + "." + p).encode()
    sig = key.sign(msg, padding.PKCS1v15(), hashes.SHA256())
    jwt = h + "." + p + "." + b64u(sig)
    req = urllib.request.Request(
        "https://api.github.com/app/installations/%s/access_tokens"
        % installation_id,
        data=b"{}",
        headers={"Authorization": "Bearer " + jwt,
                 "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28"},
        method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())["token"]


def load_config():
    with open(CONFIG_PATH, encoding="utf-8") as f:
        return json.load(f)


def require_live_pem(instance):
    pem = APPS[instance]["pem"]
    if not os.path.isfile(pem):
        if REQUIRE_LIVE:
            raise AssertionError("live .pem missing: %s" % pem)
        raise unittest.SkipTest("live .pem missing: %s" % pem)


class LiveVerifyTest(unittest.TestCase):
    """Live gate: real installation tokens against the real repo."""

    def _verify_with_token(self, token, bot_id):
        config = load_config()
        old = os.environ.get("GH_TOKEN")
        os.environ["GH_TOKEN"] = token
        try:
            gh = GitHub(config)
            return gh.verify(bot_id), gh
        finally:
            if old is None:
                os.environ.pop("GH_TOKEN", None)
            else:
                os.environ["GH_TOKEN"] = old

    def test_L1_vm_token_verifies_vm(self):
        require_live_pem("vm")
        installation_access = mint_installation_token(
            APPS["vm"]["app_id"], APPS["vm"]["installation_id"],
            APPS["vm"]["pem"])
        _, gh = self._verify_with_token(installation_access,
                                        APPS["vm"]["bot_id"])
        self.assertEqual(gh.author["name"], APPS["vm"]["login"])

    def test_L2_laptop_token_verifies_laptop(self):
        require_live_pem("laptop")
        installation_access = mint_installation_token(
            APPS["laptop"]["app_id"], APPS["laptop"]["installation_id"],
            APPS["laptop"]["pem"])
        _, gh = self._verify_with_token(installation_access,
                                        APPS["laptop"]["bot_id"])
        self.assertEqual(gh.author["name"], APPS["laptop"]["login"])

    def test_N1_cross_instance_refused(self):
        require_live_pem("vm")
        require_live_pem("laptop")
        vm_token = mint_installation_token(
            APPS["vm"]["app_id"], APPS["vm"]["installation_id"],
            APPS["vm"]["pem"])
        laptop_token = mint_installation_token(
            APPS["laptop"]["app_id"], APPS["laptop"]["installation_id"],
            APPS["laptop"]["pem"])
        with self.assertRaises(Unavailable):
            self._verify_with_token(laptop_token, APPS["vm"]["bot_id"])
        with self.assertRaises(Unavailable):
            self._verify_with_token(vm_token, APPS["laptop"]["bot_id"])

    def test_N2_owner_token_refused(self):
        result = subprocess.run(
            ["gh", "auth", "token", "--hostname", "github.com"],
            capture_output=True, text=True, timeout=30)
        if result.returncode != 0 or not result.stdout.strip():
            if REQUIRE_LIVE:
                self.fail("owner gh token unavailable for N2")
            self.skipTest("owner gh token unavailable")
        with self.assertRaises(Unavailable):
            self._verify_with_token(result.stdout.strip(),
                                    APPS["vm"]["bot_id"])


class MockVerifyTest(unittest.TestCase):
    """Offline supplement: stub request() against the fixed code."""

    def _github_with_stub(self, viewer_login, viewer_id, user_id=None,
                          user_type="Bot", branch_protected=True,
                          graphql_errors=None):
        config = load_config()
        config = dict(config)
        config["repo"] = "phamTuan207/delivery-rehearsal"
        config["repo_id"] = 1482332224
        config["branch"] = "delivery-data"
        old = os.environ.get("GH_TOKEN")
        os.environ["GH_TOKEN"] = "stub-token"
        try:
            gh = GitHub(config)
        finally:
            if old is None:
                os.environ.pop("GH_TOKEN", None)
            else:
                os.environ["GH_TOKEN"] = old
        date = formatdate(time.time(), usegmt=True)
        bot_id = APPS["vm"]["bot_id"]

        def stub(path, method="GET", data=None, raw=False):
            if path == "/repos/phamTuan207/delivery-rehearsal":
                return ({"full_name": "phamTuan207/delivery-rehearsal",
                         "id": 1482332224, "private": True,
                         "has_issues": True}, {"Date": date})
            if path == "/graphql":
                viewer = ({"login": viewer_login, "databaseId": viewer_id}
                          if viewer_login is not None else None)
                body = {"data": {"viewer": viewer}}
                if graphql_errors is not None:
                    body["errors"] = graphql_errors
                return (body, {})
            if path.startswith("/users/"):
                return ({"id": bot_id if user_id is None else user_id,
                         "type": user_type,
                         "login": viewer_login}, {})
            if "/branches/" in path:
                return ({"protected": branch_protected}, {})
            raise AssertionError("unexpected request: %s %s" % (method, path))

        gh.request = stub
        return gh

    def test_M1_matching_viewer_verifies(self):
        gh = self._github_with_stub(APPS["vm"]["login"], APPS["vm"]["bot_id"])
        gh.verify(APPS["vm"]["bot_id"])
        self.assertEqual(gh.author["name"], APPS["vm"]["login"])
        self.assertEqual(
            gh.author["email"],
            "%d+%s@%s" % (APPS["vm"]["bot_id"], APPS["vm"]["login"],
                          "users.noreply.github.com"))

    def test_M2_mismatched_viewer_refused(self):
        gh = self._github_with_stub(APPS["laptop"]["login"],
                                    APPS["laptop"]["bot_id"])
        with self.assertRaises(Unavailable):
            gh.verify(APPS["vm"]["bot_id"])

    def test_M3_graphql_errors_refused(self):
        gh = self._github_with_stub(
            APPS["vm"]["login"], APPS["vm"]["bot_id"],
            graphql_errors=[{"message": "boom"}])
        with self.assertRaises(Unavailable):
            gh.verify(APPS["vm"]["bot_id"])

    def test_M4_viewer_null_refused(self):
        gh = self._github_with_stub(None, None)
        with self.assertRaises(Unavailable):
            gh.verify(APPS["vm"]["bot_id"])

    def test_M5_databaseId_string_refused(self):
        gh = self._github_with_stub(APPS["vm"]["login"],
                                    str(APPS["vm"]["bot_id"]))
        with self.assertRaises(Unavailable):
            gh.verify(APPS["vm"]["bot_id"])

    def test_M6_user_type_not_bot_refused(self):
        gh = self._github_with_stub(APPS["vm"]["login"],
                                    APPS["vm"]["bot_id"],
                                    user_type="User")
        with self.assertRaises(Unavailable):
            gh.verify(APPS["vm"]["bot_id"])

    def test_M7_user_id_mismatch_refused(self):
        gh = self._github_with_stub(APPS["vm"]["login"],
                                    APPS["vm"]["bot_id"],
                                    user_id=1)
        with self.assertRaises(Unavailable):
            gh.verify(APPS["vm"]["bot_id"])


if __name__ == "__main__":
    unittest.main()
