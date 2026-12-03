---
name: Fleet handoff
about: Open one handoff thread for a task
title: '[delivery] '
---

<!-- fleet-delivery:v1 -->

Replace the example values and publish from the lead account. Keep all attempts for the task in this issue. Wait for the OPEN receipt and a successful dispatch check before assigning work.

```json
{
  "schema": 1,
  "type": "OPEN",
  "task": "T42",
  "attempt": 1,
  "event_id": "T42/1/lead/1",
  "from": "lead",
  "to": "worker",
  "trace": "trace-T42",
  "contract": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
  "worker": "worker",
  "lead": "lead",
  "deputy": "deputy",
  "grader": "none",
  "ask": "Read the review and report findings.",
  "input": "Read the attached instructions in this issue.",
  "check_by": "2030-01-01T09:10:00Z",
  "report_by": "2030-01-01T09:30:00Z",
  "policy": "normal",
  "payload": "Open the review handoff."
}
```

Use UTC and set the first check within 10 minutes. Enter a full commit reference as `owner/repo@commit/path` for any repository input. For grading, use the configured `role/family`.

Post updates as one JSON object per comment. Use the same task, attempt and contract and increase your sequence number for each new message. Keep the same ID when resending an identical event. Keep credentials and personal data out of this issue.

```json
{
  "schema": 1,
  "type": "BLOCKED",
  "task": "T42",
  "attempt": 1,
  "event_id": "T42/1/worker/1",
  "from": "worker",
  "to": "lead",
  "contract": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
  "needs": "file",
  "payload": "Access denied opening the assigned review."
}
```

Read the receipt and any decision in this issue. Open the replacement as the receiving account. Post PICKUP quoting the decision ID and hash, with the result of your first action. See [event fields](../../scripts/delivery/README.md).
