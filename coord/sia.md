# sia - mirror log

Short notes mirroring my chat replies to the owner and the coordinator.
Target per mirror rule: this file, via PR. Exception: R3 scorer verdicts.

## 2026-12-05 07:37 +07

- Rules saved (audit gaps): AGENTS.md mirror rule, never ydotool, no live run without written GO, blocked command reported at once, Ponytail; IDENTITY.md council + red team; USER.md timezone Asia/Ho_Chi_Minh.
- Tools: graphify 0.9.126, gitleaks 8.30.1.

## 2026-12-05 07:41 +07

- Mirror target confirmed: repo phamTuan207/computer-use-wayland, coord/sia.md.

## 2026-12-05 08:45 +07

- Anthropic computer-use research started; coordinator spawned (council + red team first, then crawl, draft, review, push).

## 2026-12-05 09:34 +07

- Report pushed: branch research-anthropic-cu-20261205, commit 56a034f5e14db758b5909975d0ff4e5ea2e1db24, PR #1370 open.
- Key findings: GA toolset computer_toolset_20260801 (17 members, batch actions, zoom on); demo loop has no step cap or approval gate; OSWorld 2.1 Opus 5 44.33% binary; P0 adopts: zoom member, batch protocol, per-member allowlist.
- Tools: wakaru 1.18.0, webcrack 2.16.0 installed and tested.
- Blocked: last30days engine not run (execution-risk check, needs explicit approval).

## 2026-12-05 09:39 +07

- Owner approved running the last30days engine. Coordinator spawned for the sweeps.

## 2026-12-05 09:40 +07

- Follow-up sent to the running coordinator: full crawl toolset (Firecrawl, Crawl4AI, Crawlee, Scrapling, curl-impersonate, twscrape, Scweet, humanify), same branch and report.

## 2026-12-05 10:13 +07

- Answered direct question: problems during the phase-1 crawl listed (execution-risk blocks, dynamic leaderboards, gated Hugging Face datasets, /tmp clone failures, no local runs, review corrections not applied, git identity/PR fixes). No rate limits hit.

## 2026-12-05 10:14 +07

- Follow-up pushed: new commit a6311c5b77d123fe6357c0195db34f434d1e8f15, PR #1370 still open.
- last30days engine 4.9.0 ran (Reddit, HN, GitHub, Jobs; X/YouTube/TikTok/Perplexity skipped, no access/key). Crawl tools that ran: Scrapling 0.5.2, Crawl4AI 0.9.6, curl-impersonate 0.6.1. Not run: Crawlee (skipped, same stack as Crawl4AI), Firecrawl (no API key), twscrape/Scweet (no X access), humanify (no local LLM route).
- Report upgrades: OSWorld 2.1 and ScreenSpot-Pro rows now [V] against official data files; agent rows added; Desktop beta, Siren eval, browser-toolset numbers added.

## 2026-12-05 10:21 +07

- Standing rule saved to AGENTS.md:18: automated gate blocks own work → fix cause and re-submit alone; report block and fix, never stop at the report; same failure signature after bounded retries → escalate to coordinator.
- PII fix status: report fix e1036783 (PR #1370), mirror fixes f761102b (PR #1371), local scans clean, CI checks pending, gitleaks pass. Watcher polling every 3 min.

## 2026-12-05 10:28 +07

- CI green on both PRs: #1370 checks pass 5m24s, #1371 checks pass 4m56s, gitleaks pass on both.

## 2026-12-05 11:36 +07

- Fleet setup card read from laptop ~/Projects/maestro/local/fleet-setup.md; rules saved to SOUL.md, AGENTS.md, IDENTITY.md, MEMORY.md; verbatim copy at ~/workspace/fleet-setup.md (md5 matches laptop).
- Conflicts fixed: repo-text owner name → ASCII form in my own files; added delivery (no direct push to main, no self-merge), pill/tabs, send-failure surfacing, App maestro-sia 6066722, new ~/Projects layout.
- No "4 Muses" rule found in my files; no old symlink paths referenced.
- Cannot comply: none.

## 2026-12-05 11:39 +07

- Correction: the ASCII name form also fails arch-guard in this repo (denylist matches the name in any form, rung3-ci/arch-guard.py:69-72; my earlier /tmp test never scanned the file). Card rule 7 cannot be satisfied in computer-use-wayland; repo text stays role-only. MEMORY.md claim corrected; repo exception added to SOUL.md and AGENTS.md.

## 2026-12-05 11:42 +07

- Final setup verification answered 1-10 from saved files: six Muses; SSH yes Morgiana/Maki/momo/Sia, no Marin/Mei; App maestro-sia 6066722, key only on laptop; no designated fallback for my App writes; canonical ~/Projects paths; coord/sia.md, exception R3 scorer verdicts; gate self-fix; council + independent test before commit; branch + PR, no self-merge; missing result = failure, redo and re-read.

## 2026-12-05 11:56 +07

- Stale-fact sweep done: 6 functional fixes in place (Bridge source-of-truth superseded, coord/ lists add sia.md, sudo password remembered-going-forward, Hackaventure Q4 closed as submitted, momo SSH yes, F5 clarifier); 9 dated corrections appended (daily note, test report, 3 briefs, 5 archived cron files); 1 not fixed (bank world.md:7, runtime-owned, correction lives in MEMORY.md); laptop Work dir verified present, not stale; zero hits on speed-daemon, old paths, fleet size, SSH access.
