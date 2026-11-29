# Computer-use plan 2026-11-29: council + redteam verdicts

Planning meeting convened 2026-11-29 14:17 +07 after the owner handed the
machine over with full autonomy. Planning only: no work item was executed.

Meeting form: 4 independent seats, no coordination between them, each driven
by a laptop CLI (the 4 Muse agents were not used, per owner order):

- Council Lens 1, GOAL VALUE: Codex (gpt-6-luna, max reasoning).
- Council Lens 2, RELIABILITY + SAFETY: FCC (fcc-claude).
- Council Lens 3, COST + EFFORT: opencode (opencode/deepseek-v4.1-flash-free).
- REDTEAM: Codex (gpt-6-luna, max reasoning).

This file is the synthesis. Where seats disagreed, the disagreement and the
deciding condition are recorded. Goal: Muses use computer-use almost never
misclick, think fast, total task time cut several-fold, overlay no flicker.
R3-L3 closed 52 PASS / 0 FAIL.

## Verified state (checked live 2026-11-29 ~14:20)

Already landed, removed from the plan: emoji UTF-16 fix (PR #1227), P2a M3,
P2a M5 count test, F1 caller audit (F1 CLOSED, P2b F1-gate satisfied), F11
narrow terminal flag (PR #1225), Pilot 2 (PR #1245), Pilot 4 M1 (PR #1248),
rung3-checks.yml on main, M17 implemented, snapshot URL redaction in
rdp_client, check_port_owner in rdp_client + rdp_smoke.

Confirmed open: user-sim Phase 0/1 not applied; hermetic gate
continue-on-error:true in origin/main workflow (35 tool-dependent tests);
read.py hardcoded CDP target IDs; import-map rot (13 stale keys, 5 ghost
edges, 4 keyless modules); P2b registry gate; speed-daemon 4 deaths on
2026-11-29 (VM replacement ~11:34, double-start flap 12:42, socket unlink
13:16, daemon+supervisor death 13:45); EC-14 FAIL 3/3; EC-61 reproduced;
R4+R3 live two-cycle test owed.

Corrections found by the seats (evidence-based):
- read.py title matching does NOT work: both pages on a port are titled
  "Muse" (pwa-send.py:26-29). The working resolver matches by URL.
- scripts/cdp.mjs:318 returns raw location.href in snapshots; _redact_url
  exists only in rdp_client.py. Whether the raw URL escapes to disk/logs is
  unverified.
- zen_live.py has _check_port_free (bind-refusal) at :369-380; whether every
  live-lane entry is covered is a call-path question, not a missing guard.
- daemon.sh / supervisor.sh check-then-spawn with no flock: the 12:42
  double-start flap has a 10-line root cause, not an architecture gap.
- arch-guard.py:77-92 compares only actual-minus-allowed, so stale import
  keys can never fail the guard. Pruning without the reverse check is
  cosmetic.
- test-seal / test-check-spare-scorer / test-pre-freeze-gate pass on the
  integration branch (3/3, 10/10, 5/5); "port or retire" is a merge.
- M28a mechanism (watchdog_append.py + 5 tests) is built and green; only the
  lane switch is missing. Watchdog traffic: 42% of commits, 92% of PRs,
  706 remote branches.

## Ranked DO list

### DO-1. R4+R3 live two-cycle overlay test (item 5) - 1h

Verdict: DO, unanimous, top-ranked by Lens 1 and Lens 3. The hide/show pair
landed 914ad171; the live proof is the smallest remaining evidence gap for
the explicit no-flicker goal. Redteam condition adopted: stills alone cannot
show flicker, so capture temporal evidence (short screen capture across both
transitions), not only final-state screenshots.

Method: opencode runs two acquire/release cycles in a dedicated test session
on the laptop, pill visible on every control action, entry via normal UI
(Super+Z/menu), no ydotool, no compositor window-close, no owner tabs.
Grader: Codex (not the author) checks the capture: pill visible in both
acquire frames, no unintended hidden frame, no duplicate pill.
Kill criteria: any frame with the pill absent while control is held = revert
the pair, do not patch around it. If the capture cannot reveal transition
artifacts, mark inconclusive, not PASS.

### DO-2. read.py target resolution by URL (item 3) - 1h

Verdict: DO, unanimous. Highest-consequence small item: a stale target ID
reads or writes the wrong conversation. Lens 3 correction adopted: resolve
by URL (pwa-driver.js / pwa-send.py pattern), NOT by title. Redteam
condition: reproduce the restart failure first; fail loud on ambiguity,
never pick the first hit.

Method: Codex ports the URL matcher into daemon-read.mjs, keeps --target as
explicit override, one focused test for ambiguity. Grader: opencode restarts
the test browser twice, confirms the returned text belongs to the named
conversation, plus a duplicate-title negative case that must fail loudly.
Kill criteria: if URL matching cannot separate the tabs in 3 live attempts,
stop and require explicit --target. Silent guessing is not allowed.

### DO-3. Speed-daemon flap fix + M28a one-lane switch (items 8 + 4i) - 2-3h + 1 week observation

Verdict: DO, unanimous; merged into one workstream per Redteam. The
supervision trigger (2 named-cause deaths) is met: 4 deaths on 2026-11-29.
Lens 3 root cause adopted: missing flock on check-then-spawn, not a missing
supervision architecture. M28a (ADOPT decision, mechanism built) is the
supervision candidate to validate, not a second design.

Method: Codex adds flock to daemon.sh and supervisor.sh start paths, makes
socket unlink conditional on owning the pid; opencode switches one watchdog
lane to watchdog_append.py append and records the before count. Grader: FCC
runs 3 forced kill/restart cycles (exactly one daemon + one supervisor
survive each, intended stops stay stopped) and after one week checks the
rolling branch: linear history, no missing tick, every earlier tip an
ancestor, material flags still produced PRs.
Kill criteria: any duplicate daemon, restart after intentional stop, lost
tick, or non-fast-forward entry loss = revert that lane immediately. If the
flap survives 3 forced cycles, escalate to the architecture decision
(systemd unit or wrapper owning both) instead of patching further.

### DO-4. Process-side time reconciliation + one intervention (missing item, Redteam Rank 1) - 2-4h

Verdict: DO measurement-first. The largest measured pools are process-side:
post-run processing 954 of 1,729 staffed-cycle minutes (55%), usage-cap pool
~62.4h, coordinator continuity ~235 min. No listed browser item attacks
these. Redteam condition: reconcile totals to source records first; if they
do not reconcile, repair measurement before automating anything. No new
dashboard without a demonstrated decision it changes.

Method: use existing run-log/usage sources; identify the two largest
repeatable post-run activities and one continuity/cap issue; trial the
smallest reversible change for a fixed sample of cycles. Grader: a non-author
checks totals against source rows and compares post-run minutes, cap loss,
and handoff time before/after. A drafted plan is not a time saving.
Kill criteria: totals do not reconcile, chosen step is not repeated, trial
adds more reporting than it removes, or improvement is within cycle
variation.

### DO-5. User-sim Phase 0 enforcement + replay (item 1, Phase 0 only) - 5h

Verdict: DO split. All seats agree the rule text already exists in several
docs; what is missing is enforcement and the replay. Phase 1's feature map,
persona library, and snapshot registry are DEFERRED (see below); the 9-run
launch checklist rides inside DO-6. Redteam condition: duplicate-check
existing briefs/controls first, add only absent requirements.

Method: opencode writes the two mandatory brief fields (user entry point,
forbidden shortcuts) + fast-reject line into the existing template (edit, do
not create), plus the 3 hard bans (no element.click()/dispatchEvent as click
proof, no hyprctl dispatch exec as Super-bind proof, no wtype for Super
chords) and the system-state bundle requirement. Codex independently replays
the last 3 passed user-facing tests entering via search/homepage/Super+Z.
Grader: a different CLI than the template author grades the replays from
files on disk.
Kill criteria: if replaying the 3 passed tests changes no verdict, the bans
are already satisfied in practice: stop, do not build Phase 1. If a replay
cannot be reproduced because the original brief lacks an entry point, record
that as a FAIL of the old brief.

### DO-6. PILOT FIRST measurements + 9-run launch checklist + P2b wrong-match collection (items 4e + 1 Phase 1 launch part + 4b measurement) - 5h, half-day cap

Verdict: DO, unanimous, time-boxed. Only source of real misclick numbers.
Three measurements kept separate in the report so one success cannot hide
another failure: (a) shadow-root / same-origin-iframe wait fixture matrix;
(b) background-tab discipline: selected-tab identity before/after RDP open,
5 reps (smoke sample, not a rate); (c) idle-lock contention, one bounded
cycle, passive. The same session runs the 9-run launch checklist (3 entry
points x cold/warm/hot) and collects the P2b wrong-match rate against a
pre-registered threshold (Lens 1 method: fixed held-out fixture set, sample
size and threshold fixed before seeing results).

Method: Codex writes fixtures + runner (stdlib, no new dependency); opencode
runs live measurements under the computer-use session, pill visible,
wall-clock Asia/Ho_Chi_Minh logging, dedicated test profile, never owner
tabs. Grader: a different CLI recomputes counts from raw logs and re-runs
one fixture cold.
Kill criteria: zero wait failures in the matrix = stop, do not grow the
matrix. Any identity change or premature action = fail, narrow follow-up
only. If background-tab measurement cannot be taken without touching an
owner tab, drop that one measurement and say so. P2b registry stays gated
unless both settling regressions pass AND the measured wrong-match upper
bound exceeds the pre-registered threshold.

### DO-7. Buildnow m-3 / m-4 / m-5 drive-by (item 4d) - 3h

Verdict: DO, unanimous on m-3/m-4; m-5 as honest skip or Node in the CI
lane (cheap either way). Evidence: rdp_client.py:1526-1537 hardcodes
wait.status "timeout" even when _classify_error returned a precise code
(tab_destroyed mislabeled); wait_for :1097-1119 swallows every exception so
an invalid expression burns the full timeout; M5 tests skip without Node.

Method: Codex, one zen-rdp commit, one test each: tab-destroyed reports
failed + destroyed code; invalid expression fails in under 1s; Node tests
run or skip with explicit reason. Grader: opencode replays each with the
tool removed and times the invalid-expression path.
Kill criteria: if m-4's syntax-vs-transient distinction cannot be made
without swallowing real transient errors, stop at "fail after 3 consecutive
identical errors". If more than two consumers of wait.status appear, keep
the old field and add wait.code.

### DO-8. Hermetic gate ratchet + merge 3 rung3-ci tests (item 2, ratchet form) - 2h

Verdict: DO ratchet; DEFER full flip (see DEFER list). Lens 2 wanted the
flip now; Lens 1 and Redteam wanted classification first; Lens 3's ratchet
resolves the disagreement: a checked-in baseline of the 35 known
stripped-only failures, a blocking step that fails on any NEW stripped-only
failure or any baselined test newly failing in the normal environment. Zero
extra CI minutes (the gate already runs both environments). The 3 named
tests merge from the integration branch where they pass; retire is wrong
(they are the only seal/spare-scorer/pre-freeze guards).

Method: Codex implements the ratchet step in rung3-ci/ and merges the 3
tests; opencode runs the gate stripped and records the diff list. Grader: a
third CLI injects one deliberate new tool dependency in a scratch copy,
confirms the blocking step goes red, removes it, confirms green.
Kill criteria: baseline edited more than 3 times in 2 weeks = ratchet is
being gamed, do the 4h skip-sweep instead. Gate runtime over 15 min = shard
(M17 already measured), do not drop.

### DO-9. Verification pair: cdp.mjs snapshot URL (4g) + zen_live guard call-path (4h) - 0.25h + 0.5-1.5h

Verdict: DO verification only; fix only on demonstrated defect. Lens 3
verified zen_live.py already refuses busy ports (_check_port_free), so 4h
re-implementation is DROP; Lens 2 found check_port_owner not called in
zen_spaces.py, so call-path coverage is the open question. For 4g, Lens 2
verified raw location.href at cdp.mjs:318; Lens 3's deciding question is
whether any writer persists cdp.mjs output to disk.

Method: opencode greps every writer of cdp.mjs output (stdout consumers,
logs, manifests) and runs one synthetic sentinel-URL test in a test profile;
Codex traces the zen_live call graph (Graphify first) from every live entry
to the port check. Grader: a second reviewer checks sentinel absence in
exported output and one owned-port + one wrong-owner result from logs.
Kill criteria: clean negative on either = close as verified, no code. Do
not build a second redactor or guard; reuse _redact_url / existing check.
Never use a real secret or owner tab in the sentinel test.

### DO-10. zen_cli tab.url freshness (item 4f) - 1h drive-by

Verdict: DO as drive-by (3 seats DO; Redteam DEFER until a caller is shown
to decide from the early value - adopted as the kill criterion). Evidence:
zen_cli.py cmd_open returns before navigation, url is about:blank; RDP
shows the real URL.

Method: Codex, inside any zen_cli commit: poll up to ~2s for a
non-about:blank URL, return url + url_pending. Grader: opencode opens a
slow fixture URL, confirms url_pending true at return and url correct after
poll.
Kill criteria: if the poll adds over 1s to median open, revert to returning
url_pending immediately without waiting. If no caller consumes the early
value, close with evidence.

### DO-11. Four-metric goal scorecard protocol (missing item, Lens 1) - 0.5-1 day, measurement only

Verdict: DO measurement-only. R3-L3's 52/0 is pass/fail correctness, not
wrong-target rate, think time, wall time, or flicker. Without a paired
before/after report the "several-fold" goal cannot be claimed.

Method: pick one representative non-destructive task; freeze its UI entry
path and system state; record the four metrics before/after; non-author
grades the evidence. Not permission to run the paused Polygon test.
Kill criteria: stop if before/after cannot hold the same state, or evidence
is scripted/shortcut-only.

### DO-12. Import-map prune + reverse check (item 4a) - 1.5h drive-by

Verdict: DO as drive-by only (Lens 1 and Redteam DEFER standalone; Lens 3:
pruning alone is cosmetic). One commit inside any arch-guard touch: prune
13 stale keys + 5 ghost edges, add empty keys for 4 import-free modules,
add the 2-line reverse check (allowed-minus-actual reported as stale).
Grader: Codex deletes a scratch module, confirms the guard names the stale
key, restores, confirms PASS.
Kill criteria: if the reverse check flags over 20 legitimate edges on a
clean tree, drop the map and rely on the AST scan alone.

DO total: roughly 23-28 hours of implementer time plus observation windows.
Tier A (DO-1 to DO-3): about 5h. Tier B (DO-4 to DO-8): about 17h.
Tier C (DO-9 to DO-12): about 4-6h.

## DROP list

- Item 9, RDP smoke on Zen version change: already automated in the
  zen-laptop-health watch (step 1b). Replanning duplicates a closed loop.
  Reopen only if the watch misses a version-change failure.
- Item 7 in-house fix (EC-61): upstream session-save timing; in-house fix
  cost unbounded, workaround ("do not close the window holding Essentials")
  costs nothing. Upstream report is DEFER (owner approval), not DROP.
- Item 4b duplicate settling-test work: tests already landed as code; only
  the rate measurement remains, folded into DO-6.
- Item 6 synthetic-drag tuning: synthetic drag failed 3/3 with a known
  dragover-dwell limitation; tuning automation to prove a synthetic path is
  waste. Human-hand check is DEFER (owner's hand).
- Item 1 Phase 1 feature map / persona library / snapshot registry as
  standing process: 5+ days of documents that rot on every UI change,
  reviewed forever. Gated experiments only, per the research proof gates.
- Item 4h guard re-implementation: zen_live already refuses busy ports;
  only call-path verification survives (DO-9).
- Fixing all 35 hermetic tests with tool fakes: 4-6h of fakes to maintain;
  the ratchet (DO-8) gives the same regression net for 2h.
- A second M28a/watchdog design discussion: decide and validate the
  already-adopted candidate (DO-3).

## DEFER list (with gates)

- Item 2 full gate flip (continue-on-error to blocking for all 35): gate =
  supported CI environment green with failures classified (hermetic vs
  declared-tool vs external integration). Until then the ratchet (DO-8) is
  the blocking net. No retirement of the 3 named tests without a recorded
  replacement.
- Item 4b P2b registry: gate = both settling regressions pass AND measured
  wrong-match upper bound exceeds the pre-registered threshold (DO-6
  collects the rate). Reopen trigger also: first misclick traced to a stale
  element reference.
- Item 4c P4 move/switch Spaces/Folders: gate = zen-mcp adoption decision
  recorded AND a recurring user task demonstrates cost. Any test in a
  disposable profile/workspace only.
- Item 6 EC-14 human-hand confirmation: gate = the owner's hand, one drag
  in a disposable Zen window. If human drag also detaches, keep the defect
  with exact version + UI path; if it works, close as synthetic limitation.
- Item 7 EC-61 upstream report: gate = owner approval, and recurrence in a
  real task. Repro already recorded with evidence (batch2-results).
- Item 10 Final Codeforces Polygon test (5 problems, Muse alone): gate =
  the owner's explicit word; runs LAST, after Tier A/B. Keep the
  five-problem list frozen so the run is a single command when the gate
  opens. Kill: stop if cap limits make the run unrepresentative.
- Watchdog branch backlog cleanup (706 remote branches, pre-M28a): gate =
  M28a one-lane switch (DO-3) proves out for one week. Then one bulk
  cleanup; every clone and review queue pays the backlog until then.
- improvements/ archive (1,181 files, 39 MB) and 23 duplicate checkouts
  (204 MB, mixed tips): gate = after DO-3; one "archive by month" move and
  one canonical-checkout marker. Reviewing stale trees is a correctness
  risk, so this is not pure cosmetics.
- M17 laptop re-measurement: verify status first (integration record says
  pending; coordinator snapshot says implemented). Measures test-suite
  feedback time, not browser-task time; below DO-11 in priority.

## Owner actions (not team work)

- Polygon password rotation: the historical session in git history is
  treated as burned; sign out / change password.
- GitHub email privacy: enable (merges currently show real email).
- EC-14: one human drag of a tab between two disposable Zen windows.
- EC-61: approve or decline an upstream Zen report.
- Item 10: the word to run the final Polygon test (last).

## Standing rules for every DO item

Ponytail for all code: smallest complete change, reuse first, stdlib before
deps, one small test for non-trivial logic, never cut validation/security/
error handling. Graphify for codebase context: query the graph instead of
re-reading. TEST LIKE A NORMAL USER: enter via search/homepage/Super+Z/menu,
click through UI; no deep links, no direct commands, no internal setters;
evidence shows entry+path+action+result; every test brief carries user entry
point + forbidden shortcuts. Never ydotool. Never compositor window-close
on the owner's workspace. Never close/navigate owner-opened tabs. Pill must
show on any agent control. Super-detailed logging (fail, reasoning, tried,
decision, fix, result) with wall-clock Asia/Ho_Chi_Minh. Kill stuck agents
immediately. No self-grading: grader is never the author. Check before
installing anything. Log key events via the master event log helper.

## Dissent record

- Item 2: Lens 2 wanted the gate flipped now; Lens 1 + Redteam wanted
  classification first. Deciding condition: ratchet first (DO-8), full flip
  only on supported-CI green.
- Item 4h: Lens 2 spot check said the guard is missing from the live lane;
  Lens 3 found _check_port_free already refuses busy ports. Both can hold
  (different lane files). Deciding condition: call-path verification (DO-9)
  before any patch.
- Item 4i/8: Lens 1 deferred M28a (no minute saving claimed); Lens 3 and
  Redteam ranked it high (42% of commits, 92% of PRs; supervision trigger
  met). Deciding condition: one-lane switch with one-week observation and
  lost-tick kill criteria (DO-3).
- Item 1: Lens 2 ranked full Phase 0+1 first; Lens 3 + Redteam split it
  (enforcement now, Phase 1 extras gated). Deciding condition: replay
  verdicts (DO-5 kill criteria).
- Item 4f: Redteam deferred until a caller is shown; 3 seats DO. Adopted as
  drive-by with the caller check as kill criterion (DO-10).
- Meeting itself (Redteam): planning the full list is not the best use of
  the next hours unless process-side pools (DO-4) and the scorecard (DO-11)
  are funded. Adopted: both are in the DO list.
