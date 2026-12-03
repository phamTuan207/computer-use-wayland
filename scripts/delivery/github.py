"""GitHub transport. The configured private repo and protected ref are verified."""

import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from core import ROOT, Rejected, dump


class Unavailable(RuntimeError):
    pass


class Race(Unavailable):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class GitHub:
    def __init__(self, config):
        self.config = config
        self.repo = config["repo"]
        self.prefix = f"/repos/{self.repo}"
        self.branch = config["branch"]
        self.ref = f"{self.prefix}/git/refs/heads/{quote(self.branch, safe='/')}"
        self.end = monotonic() + 300
        self.server_date = None
        self.started = None
        self.logins = {}
        self.opener = build_opener(NoRedirect())
        self.credential = os.environ.get("GH_TOKEN") or self.read_auth()

    def budget(self):
        left = self.end - monotonic()
        if left <= 0:
            raise Unavailable("five-minute scan budget exhausted")
        return left

    def read_auth(self):
        result = subprocess.run(["gh", "auth", "token", "--hostname", "github.com"],
                                capture_output=True, timeout=self.budget(), check=False)
        if result.returncode or not result.stdout.strip():
            raise Unavailable("GitHub authentication unavailable")
        return result.stdout.decode("ascii").strip()

    def request(self, path, method="GET", data=None, raw=False):
        url = "https://api.github.com" + path
        headers = {"Authorization": "Bearer " + self.credential, "User-Agent": "fleet-delivery",
                   "Accept": "application/vnd.github.raw+json" if raw else "application/vnd.github+json",
                   "X-GitHub-Api-Version": "2022-11-28", "Content-Type": "application/json",
                   "Cache-Control": "no-cache"}
        request = Request(url, headers=headers, method=method,
                          data=dump(data).encode() if data is not None else None)
        try:
            with self.opener.open(request, timeout=min(30, self.budget())) as response:
                payload = response.read(10_000_001)
                if len(payload) > 10_000_000:
                    raise Unavailable("GitHub response exceeded read limit")
                return (payload if raw else json.loads(payload), response.headers)
        except HTTPError as error:
            if path == self.ref and method == "PATCH" and error.code in {409, 422}:
                raise Race("ref did not accept the fast-forward") from None
            if error.code in {403, 429} and ("Retry-After" in error.headers
                                              or error.headers.get("X-RateLimit-Remaining") == "0"):
                raise Unavailable("GitHub throttled requests", error.headers.get("Retry-After"),
                                  error.headers.get("X-RateLimit-Reset")) from None
            raise Unavailable(f"GitHub {method} returned HTTP {error.code}") from None
        except (URLError, OSError, ValueError):
            raise Unavailable(f"GitHub {method} did not return a complete response") from None

    def verify(self, bot):
        repo, headers = self.request(self.prefix)
        if (repo["full_name"].lower() != self.repo.lower() or repo["id"] != self.config["repo_id"]
                or not repo["private"] or not repo["has_issues"]):
            raise Unavailable("repository identity, privacy or Issues configuration differs")
        try:
            self.server_date = parsedate_to_datetime(headers["Date"])
        except (TypeError, ValueError):
            raise Unavailable("clock_unknown: missing GitHub Date") from None
        self.started = monotonic()
        if abs((self.server_date - datetime.now(timezone.utc)).total_seconds()) > 30:
            raise Unavailable("clock_unknown: local and GitHub clocks differ by over 30 seconds")
        result, _ = self.request("/graphql", "POST",
                                 {"query": "query { viewer { login databaseId } }"})
        data = result.get("data") if isinstance(result, dict) else None
        viewer = data.get("viewer") if isinstance(data, dict) else None
        if (not isinstance(result, dict) or result.get("errors")
                or not isinstance(viewer, dict)
                or not isinstance(viewer.get("login"), str)
                or not viewer["login"].endswith("[bot]")
                or type(viewer.get("databaseId")) is not int
                or viewer["databaseId"] != bot):
            raise Unavailable("GitHub account differs from the configured scanner")
        login = viewer["login"]
        user, _ = self.request("/users/%s" % quote(login, safe=""))
        if (not isinstance(user, dict) or user.get("id") != bot
                or user.get("type") != "Bot" or user.get("login") != login):
            raise Unavailable("GitHub account differs from the configured scanner")
        self.author = {"name": login,
                       "email": f'{bot}+{login}@users.noreply.github.com'}
        branch, _ = self.request(f"{self.prefix}/branches/{quote(self.branch, safe='')}")
        if not branch["protected"]:
            raise Unavailable("delivery data branch is unprotected")

    def now(self):
        return self.server_date + timedelta(seconds=monotonic() - self.started)

    def pages(self, path):
        seen = set()
        while path:
            if path in seen:
                raise Unavailable("GitHub pagination loop")
            seen.add(path)
            page, headers = self.request(path)
            if not isinstance(page, list):
                raise Unavailable("GitHub pagination did not return a list")
            yield from page
            links = [part.split(";", 1)[0].strip()[1:-1]
                     for part in headers.get("Link", "").split(",") if 'rel="next"' in part]
            path = None
            if links:
                url = urlsplit(links[0])
                if len(links) != 1 or url.scheme != "https" or url.netloc != "api.github.com":
                    raise Unavailable("GitHub pagination left the API")
                path = url.path + "?" + url.query

    def issues(self):
        return list(self.pages(self.prefix + "/issues?state=all&per_page=100"))

    def issue(self, number):
        return self.request(f"{self.prefix}/issues/{number}")[0]

    def comments(self, number):
        return list(self.pages(f"{self.prefix}/issues/{number}/comments?per_page=100"))

    def opened(self, issue):
        query = """query($id: ID!) {
          node(id: $id) { ... on Issue { body lastEditedAt author { ... on User { databaseId } } } }
        }"""
        result, _ = self.request("/graphql", "POST", {"query": query,
                                                        "variables": {"id": issue["node_id"]}})
        node = (result.get("data") or {}).get("node")
        if result.get("errors") or not node or not node.get("author"):
            raise Unavailable("could not verify the issue body and edit history")
        return {"id": f'issue-{issue["number"]}', "body": node["body"],
                "user": {"id": node["author"].get("databaseId")},
                "created_at": issue["created_at"], "updated_at": node["lastEditedAt"],
                "issue_body": True}

    def edited(self, comment):
        query = """query($id: ID!) { node(id: $id) { ... on IssueComment { body lastEditedAt } } }"""
        result, _ = self.request("/graphql", "POST", {"query": query,
                                                        "variables": {"id": comment["node_id"]}})
        node = (result.get("data") or {}).get("node")
        if result.get("errors") or not node:
            raise Unavailable("could not verify the comment edit history")
        return bool(node["lastEditedAt"] or node["body"] != comment["body"])

    def file(self, commit, path):
        return self.request(f"{self.prefix}/contents/{quote(path, safe='/')}?ref={commit}", raw=True)[0]

    def payload(self, commit, path):
        try:
            revision, _ = self.request(f"{self.prefix}/git/commits/{commit}")
            tree = revision["tree"]["sha"]
            parts = path.split("/")
            for index, component in enumerate(parts):
                listing, _ = self.request(f"{self.prefix}/git/trees/{tree}")
                if listing["truncated"]:
                    raise Unavailable("pinned file tree listing was truncated")
                node = next((item for item in listing["tree"] if item["path"] == component), None)
                if not node or (index < len(parts) - 1 and node["type"] != "tree"):
                    raise Rejected("pinned file does not exist")
                tree = node["sha"]
            if node["mode"] not in {"100644", "100755"} or node["size"] > 1_000_000:
                raise Rejected("pinned payload must be a regular file within the size limit")
            data, _ = self.request(f"{self.prefix}/git/blobs/{tree}", raw=True)
            if len(data) != node["size"]:
                raise Unavailable("pinned file size did not reconcile")
            return data
        except Unavailable as error:
            if error.args == ("GitHub GET returned HTTP 404",):
                raise Rejected("pinned file or commit cannot be read") from None
            raise

    def mention(self, principal):
        if principal not in self.logins:
            user, _ = self.request(f"/user/{principal}")
            if user["id"] != principal:
                raise Unavailable("GitHub mention identity differs from the role table")
            self.logins[principal] = "@" + user["login"]
        return self.logins[principal]

    def head(self):
        return self.request(self.ref)[0]["object"]["sha"]

    def snapshot(self, head):
        commit, _ = self.request(f"{self.prefix}/git/commits/{head}")
        manifest = json.loads(self.file(head, ROOT + "/index.json"))
        tickets = {key: json.loads(self.file(head, f"{ROOT}/{key}/state.json"))
                   for key in manifest["tickets"]}
        return commit["tree"]["sha"], manifest, tickets

    def commit(self, head, tree, files, *, before=None):
        entries = [{"path": path, "mode": "100644", "type": "blob", "content": dump(value) + "\n"}
                   for path, value in sorted(files.items())]
        new_tree, _ = self.request(self.prefix + "/git/trees", "POST",
                                   {"base_tree": tree, "tree": entries})
        new_commit, _ = self.request(self.prefix + "/git/commits", "POST",
                                     {"message": "delivery: record intake and deadlines",
                                      "tree": new_tree["sha"], "parents": [head],
                                      "author": self.author, "committer": self.author})
        sha = new_commit["sha"]
        if before is not None and self.now() >= before:
            raise Race("report deadline elapsed before ledger write")
        ref, _ = self.request(self.ref, "PATCH", {"sha": sha, "force": False})
        if ref["object"]["sha"] != sha or self.head() != sha:
            raise Race("data ref advanced before read-back")
        return sha

    def comment(self, number, text):
        return self.request(f"{self.prefix}/issues/{number}/comments", "POST", {"body": text})[0]

    def reopen(self, number):
        self.request(f"{self.prefix}/issues/{number}", "PATCH", {"state": "open"})
        if self.issue(number)["state"] != "open":
            raise Unavailable("issue reopen could not be read back")


def boot_id():
    return Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
