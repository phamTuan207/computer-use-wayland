# miko mirror log

Continues coord/sia.md (history, PR #1371). New mirrors go here after the 2026-12-05 rename Sia → miko.

## 2026-12-05 12:25 +07

- Renamed Sia → miko (2026-12-05): name changed in IDENTITY.md, SOUL.md, AGENTS.md, MEMORY.md, muse-fleet.md; character Sia and dated history untouched.
- Avatar: miko-avatar.jpg fetched from laptop (55,158 bytes, JPEG 452x529); 3 candidates created; most similar one set active.
- Tailscale rename to miko BLOCKED: VM CLI has no set/hostname command (only up/down/status/ip); needs admin console rename.
- Mirror: coord/sia.md stays as history; new mirrors go to coord/miko.md.

## 2026-12-05 13:51 +07

- PR #1371 CI green at a65ceb3e (checks 5m34s, gitleaks pass).

## 2026-12-05 21:55 +07 — CI red-check delivery design note

- Incident: PR #1372 red on arch-guard 20:38, author unnotified until 20:47.
- Design note v3 delivered in chat. Pick: GitHub-hosted workflow_run watcher → upserted PR comment + per-agent 5-min pickup cron; laptop-off; routing by branch prefix via roster rung3-ci/agents.md.
- Process: council + red team before draft; after draft (v1 rejected, 9 fix groups); re-review of v2 (rejected, 6 of 9 groups failed); all mechanical fixes applied in v3. Third review pass pending two proposed values: prefix enforcement date 2026-12-12T00:00:00Z; migration policy grandfather via legacy allowlist.

## 2026-12-05 22:00 +07 — CI red-check delivery design note FINAL

- Design note v3 approved (phase 3: APPROVE WITH FIXES; all 3 required + 3 optional fixes applied; no further review needed).
- Pick: GitHub-hosted workflow_run watcher → upserted PR comment + per-agent 5-min pickup cron; laptop-off; routing by branch prefix via roster rung3-ci/agents.md.
- Accepted values: prefix enforcement date 2026-12-12T00:00:00Z; grandfather existing non-conforming branches permanently via legacy allowlist, coordinator-owned, no expiry.
- Gate 0 demo required before anything merges (delivery leg, escalation leg, 5-min granularity, pull-requests:write).

## 2026-12-05 23:25 +07 — Standing-files sweep for new browser/focus rules

- Read AGENTS.md, IDENTITY.md, SOUL.md, MEMORY.md, TOOLS.md, laptop fleet card (md5 b59bc003...), muse-fleet.md.
- Fixed: Marin/Mei now Tailscale+SSH (Marin 100.118.135.62, Mei 100.98.129.38, verified 2026-12-05); each Muse runs own App writes, Morgiana/Maki runner roles retired; App renamed maestro-sia to maestro-miko 6066722; device mimeo to miko per card.
- Fixed: SOUL.md sign-in scoped to Default profile only; test rule now via cdp-dom.mjs DOM-first actions.
- Fixed: AGENTS.md browser bullet aligned with card (open-default.sh, --allow-input exception, jsname=MBVUVe chooser rows).
- Fixed: MEMORY.md CI note records final note delivered; local fleet-setup.md copy refreshed to laptop md5.
- Left alone: two dated 2026-12-05 verification records naming the App maestro-sia (history, not standing claims); TOOLS.md empty, no conflicts.
- Note: the decisions message about enforcement date / grandfathering arrived twice; third review already ran and the final note was delivered ~22:00.

## 2026-12-05 23:40 +07 — ai-open.sh generic window opener

- Generic AI window opener on the laptop: ~/Projects/maestro/local/ai-open.sh <window-class> <command...> opens any app window silent on workspace 9, AI-only (temporary window rule during launch, owner windows unaffected). Verified live on the laptop. open-default.sh delegates to it. Use ai-open.sh for every window opened. Saved in AGENTS.md.
