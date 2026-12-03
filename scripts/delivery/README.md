# Fleet handoff delivery

Use one Issue per task. Open subsequent attempts in the same Issue with a new
`OPEN` comment, a new attempt number, and the first sequence for that attempt.
The handoff remains open until the action and recipient pickup are recorded.
When an Issue is closed with work still due, the scanner reopens it.

## Issue protocol

From the repo homepage, open **Issues**, select the assigned issue, and post the
event as JSON. The [issue template](../../.github/ISSUE_TEMPLATE/delivery.md)
shows the required envelope and a blocker example. A receipt confirms the ledger
write. The intended recipient reads the decision and opens any linked file
before posting a pickup. The account posting the comment must match the numeric
GitHub account ID configured for its role. Each actor starts at sequence 1 per
attempt. Resend an unchanged event with the same ID. Use a new ID for a corrected
event after a decision or content rejection. A gap defers later sequences until
the missing event arrives.

| Type | Additional fields |
| --- | --- |
| OPEN | `trace`, `worker`, `lead`, `deputy`, `grader`, `ask`, `input`, `check_by`, `report_by`, `policy`. Use `policy: normal` and `grader: none` or `role/family`. The input can be an inline instruction or a pinned repo file. |
| BLOCKED, ERROR, QUESTION | `needs`. BLOCKED and ERROR also allow `source`, `last_step`, and `evidence_ref`. QUESTION allows `evidence_ref`. |
| RESULT | `evidence_ref`. For a file payload, use `file` and an empty `payload`. Optional `body_sha256` is independently recomputed. Inline payloads can also provide `body_sha256`. |
| PROGRESS | `milestone`, `evidence_ref` with fresh bytes. Set `await_ui: true` before a known approval step. |
| PROXY | `source` as a stable `chat:` reference, `needs`, and `reply_to` containing the investigation event ID. The investigating deputy posts the screened transcription and directs it to the worker. |
| DECIDE | `reply_to`, `body_sha256`, `holder`, `epoch`, `action`, `next_holder`, `instruction`, `pickup_by`. The current holder may include `report_by` and `reason` together to approve a new report deadline for active work. |
| PICKUP | `reply_to`, `decision_sha256`, `observed`. The next worker check and report use `next_check_by` and `report_by` when resuming paused work. A deputy can pick up a transfer by quoting the event ID and hash from the transfer wake, with `to` set to the lead. For a normal pickup, set `to` to the decision author. |
| OVERRIDE | `scope` as `task/attempt` or `fleet`, `reason`, `expires`, `owner`. The actor must have override permission. |
| GRADE_ACK | `commit` from the Maestro submission, sent by the configured grader to the worker. |
| GRADE_VERDICT | `commit`, `verdict` (`ship` or `bounce`), `diff_hash`, `case_id`, `evidence_hash`, sent by the configured grader to the worker. |

Use `repo-owner/repo@full-commit/path` for `evidence_ref`, `file`, and
`provide_input`. Regular file payloads are limited to one megabyte of UTF-8
text so both privacy checks can run. The receipt hashes the original bytes,
including whitespace and line endings. Pin an existing file in the same repo.
Permissions for the receiving account are checked by having that account open
the file, then record the result in PICKUP. Keep sensitive content out of
comments, including rejected submissions that remain visible in GitHub.

Actions are `provide_input`, `answer`, `request_changes`, `route_approval`,
`handoff`, `complete`, `stop`, and `resolve_conflict`. Include `input` for
`provide_input` and `child` (an existing `task/attempt` for the next holder) for
`handoff`. Include a pinned `evidence_ref`, `observation: approval_observed`,
and `approval_scope` to route an observed card to an authorized approver. The
approver records the decision on the actual card and posts pickup with the
result. The deputy then posts another decision to the worker. For a conflict,
use the conflict reference from the HOLD notice and record an adjudication
before asking the worker to pick it up.

A deadline approval must be recorded in the ledger before the current report
deadline and can change it once per attempt. Only fresh PROGRESS moves the
check for active work. A question pickup keeps both deadlines. After a blocker
is cleared, the worker records both new deadlines in PICKUP.

## Scanner deployment

Keep scanner and wake settings outside the checkout. A config has this shape
with deployment values substituted for the examples.

```json
{
  "repo": "fixture/delivery",
  "repo_id": 99,
  "branch": "delivery-data",
  "scanners": {"vm": 110, "laptop": 111},
  "roles": {
    "worker":  {"id": 101, "permissions": []},
    "lead":    {"id": 104, "permissions": ["lead"]},
    "deputy":  {"id": 105, "permissions": ["deputy"]},
    "approval":{"id": 106, "permissions": ["approver"]},
    "ops":     {"id": 107, "permissions": ["override"]}
  },
  "wake": ["/path/to/primary-adapter"],
  "oncall": ["/path/to/independent-adapter"],
  "maestro": "/path/to/maestro/tickets/ticket.py"
}
```

The scanner verifies the repository ID, private visibility, enabled Issues, its
own GitHub App identity, and a protected data branch. Use two authenticated scanner
Apps and dedicated, distinct IDs for roles. Run the scan with a `GH_TOKEN` that is
an installation access token minted from the scanner App private key; the scanner
proves the token belongs to the configured scanner bot through the GraphQL viewer,
not through the REST user endpoint (which installation tokens cannot call). Grant
scanners Issue read/write and Contents read/write on the private repo. Restrict the
data branch to scanner writers, with force updates and deletion disabled. Initialize
it with an empty index.

```json
{"schema":1,"tickets":[],"sources":{},"outbox":{},"health":{},"observations":{},"started_at":null}
```

On each host, place `fleet-delivery@.service` and that host's timer under
the user systemd unit directory. Set `DELIVERY_SCRIPT` and `DELIVERY_CONFIG`
to absolute paths in `~/.config/fleet-delivery/service.env`. The VM can call the
same scan from its existing two-minute hook in place of the VM timer. Schedule
one GitHub entry per host. The scanner records a local result beside its config
and attempts a protected ledger update on a successful full scan. To confirm a
full scan, check coverage, oldest deadline, backlog, read-back head, and the
other instance's observed cycle. Failure to reconcile Issue pages or commit the
result fails the scan closed.

The two adapters consume a JSON request on stdin. The response is JSON with
`wake_id`, `accepted`, and `received`. Set `received` only after reading back
the matching recipient acknowledgment. Adapters must reconcile repeated IDs
before acting again. The independent adapter must reach the on-call recipient
outside the lead session. The scanner also posts a receipt or action notice in
the Issue. If a comment's outcome cannot be read back, its status is ambiguous
and the affected worker stays held pending reconciliation or a scoped override.
Adjustments to role settings and external adapters are host configuration.

Dispatch through the gate before sending an assignment. Only act on a fresh
`dispatch` result with exit 0. It records the grant on the same ref as the
checked deadlines, so a repeated invocation cannot grant the same dispatch.
A lost grant response needs reconciliation against the ledger and the destination.

```sh
python3 -B scripts/delivery/scan.py --config "$DELIVERY_CONFIG" --instance vm dispatch TASK 1
```

Existing chat, file, and log readers can signal an active task by stable ID.
Signals wake the lead and leave deadlines and closure authority with the ledger.

```sh
python3 -B scripts/delivery/scan.py --config "$DELIVERY_CONFIG" --instance vm signal TASK 1 chat:source/sequence
```

For graded tasks, configure worker and grader `family` and add `grader`
permission to the assigned grader. The scanner runs the Maestro CLI with a
temporary `--store` copied from the current ledger. Grade acknowledgment and
verdict bind to the submitted commit. Handoff acknowledgment carries no release
authority.

## Offline rehearsal

```sh
python3 -B scripts/delivery/rehearse.py --output /path/to/new-evidence-directory
```

F01, F02 and F03 use separate fixtures for Issues, side chat, the approval card
and the on-call inbox. The run records modeled deadline deltas, real wall time
for the local run, hash receipts, and receiving-side fixture reads. Evidence for
live permissions, latency and recipient notification requires a private rehearsal
repo and the account-specific UI path.
