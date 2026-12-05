# Version Freeze — Anthropic Computer Use Research

- **Freeze date (UTC):** 2026-12-05
- **Repo:** `computer-use-wayland`, branch `research-anthropic-cu-20261205`
- **Base HEAD:** `671d49722177e527de16a626d3093f8979339886` (verified clean, `git status --short --branch`, before writing)
- **Purpose:** Pin every external version, commit, and date the research depends on, so later work can detect drift. Each item records its retrieval date in UTC. Verbatim quotes are from the source as retrieved on 2026-12-05 UTC. Nothing in this file was asserted from a secondary source where the primary source was available; secondary sources are labelled as such.

## 1. Anthropic computer-use documentation

| Field | Value |
|---|---|
| Source | Anthropic Claude Platform Docs — Computer use tool |
| URL | https://platform.claude.com/docs/en/agents-and-tools/computer-use |
| Access date (UTC) | 2026-12-05 |
| Version / status as stated | Current toolset `computer_toolset_20260801`, 17 member tools, no beta header required. Earlier versions `computer_20251124` and `computer_20250124` remain available in beta with their beta headers. |
| Key facts as stated | "The computer use tool is an Anthropic-defined client toolset: one `{\"type\": \"computer_toolset_20260801\"}` entry in `tools` gives Claude 17 member tools such as `screenshot`, `left_click`, `type`, and `zoom`." "Add the computer use toolset to the `tools` array of a Messages API request as `{\"type\": \"computer_toolset_20260801\"}`. The request needs no beta header." "Two earlier versions of the computer use tool are available in beta." Member tools: `screenshot`, `zoom`, `left_click`, `right_click`, `middle_click`, `double_click`, `triple_click`, `left_click_drag`, `mouse_move`, `left_mouse_down`, `left_mouse_up`, `cursor_position`, `scroll`, `type`, `key`, `hold_key`, `wait`. Toolset definition overhead: "about 4,500 input tokens to a request: about 4,590 on Claude Sonnet 5 and about 4,520 on the other supported models." Supported models for the toolset (Availability section): Claude Fable 5.2, Fable 5.1, Fable 5; Mythos 5.2, Mythos 5.1, Mythos 5, Mythos Preview; Opus 5.5, Opus 5, Opus 4.8; Opus 4.7, Opus 4.6, Opus 4.5 (requires earlier version); Sonnet 5.5, Sonnet 5; Sonnet 4.6 (requires earlier version); Haiku 5.5; Haiku 4.5 (requires earlier version). Not available in Claude Managed Agents. |
| Status | Retrieved OK, 2026-12-05 01:54 UTC (page crawl timestamp). |

## 2. Platform tool-reference

| Field | Value |
|---|---|
| Source | Anthropic Claude Platform Docs — Tool reference |
| URL | https://platform.claude.com/docs/en/agents-and-tools/tool-use/tool-reference |
| Access date (UTC) | 2026-12-05 |
| Version / status as stated | Toolset version table as stated on the page (see below). |
| Key facts as stated | Computer use tool row: types `computer_toolset_20260801`, `computer_20251124`, `computer_20250124`; execution Client; beta headers `computer-use-2025-11-24`, `computer-use-2025-01-24` (apply to the two earlier versions only; the toolset takes none). "Successor: `computer_toolset_20260801` is the stable successor to the beta `computer_20251124` and `computer_20250124` versions, which are available on the models listed for them under Earlier tool versions. `browser_toolset_20260801` is the first version of the browser use tool. Both are client toolsets." Full tool table on the page: `web_search_20260318` / `web_search_20260209` / `web_search_20250305`; `web_fetch_20260318` / `web_fetch_20260309` / `web_fetch_20260209` / `web_fetch_20250910`; `code_execution_20260521` / `code_execution_20260120` / `code_execution_20250825`; `advisor_20260301` (beta header `advisor-tool-2026-03-01`); `tool_search_tool_regex_20251119` / `tool_search_tool_bm25_20251119`; `mcp_toolset` (beta header `mcp-client-2025-11-20`); `memory_20250818`; `bash_20250124`; `text_editor_20250728` / `text_editor_20250124`; `computer_toolset_20260801` / `computer_20251124` / `computer_20250124`; `browser_toolset_20260801`. |
| Status | Retrieved OK, 2026-12-05 01:53 UTC (page crawl timestamp). |

## 3. Anthropic release notes — computer-use GA

| Field | Value |
|---|---|
| Source | Anthropic Claude Platform release notes |
| URL | https://platform.claude.com/docs/en/release-notes/overview |
| Access date (UTC) | 2026-12-05 |
| Version / status as stated | GA date settled by the primary source (see quote). Toolset name `computer_toolset_20260801`. |
| Key facts as stated | Under the heading "### August 19, 2026": "The computer use tool is out of beta on the Claude API as the `computer_toolset_20260801` toolset: no beta header, batch actions (several actions in one turn), `zoom` enabled by default, and per-member configuration through `configs`. Earlier beta versions remain available." Same entry: "We've launched the browser use tool (`browser_toolset_20260801`)"; "Both toolsets are available for Claude Fable 5, Claude Mythos 5, Claude Opus 5, Claude Sonnet 5, and Claude Opus 4.8 on the Claude API." Under "### August 20, 2026": "The computer use and browser use toolsets (`computer_toolset_20260801` and `browser_toolset_20260801`) are now available on Google Cloud for Claude Fable 5, Claude Mythos 5, Claude Opus 5, Claude Sonnet 5, and Claude Opus 4.8." Under "### October 7, 2026": "Python SDK 1.12.0 and TypeScript SDK 0.132.0 add classes, in beta, for the browser use tool and the computer use tool." |
| Status | Retrieved OK, 2026-12-05 01:54 UTC. Note: the bare URL `https://platform.claude.com/docs/en/release-notes` did NOT return release notes in the text fetch (it resolved to the "System prompts" page); the working canonical URL is `.../release-notes/overview`. The GA date above comes from the official release-notes page itself, so it is settled, not inferred from secondary coverage. Secondary sources that agree (recorded only as corroboration, not as the basis): ecorpit.com and claude.vi.ki both state 19 August 2026; freshsynapse.com states 20 August 2026 — that disagreement is exactly why the primary source is cited. |

## 4. Demo repo — anthropics/anthropic-quickstarts

| Field | Value |
|---|---|
| Source | GitHub — anthropics/anthropic-quickstarts (cloned to /tmp/quickstarts, depth 1) |
| URL | https://github.com/anthropics/anthropic-quickstarts |
| Access date (UTC) | 2026-12-05 |
| HEAD commit | `4a4224bdf0e9cfb3332167b69c90457403813625` |
| HEAD commit date | 2026-11-06T14:37:53-05:00 |
| HEAD commit subject | `Knowledge wiki: rebuild the quickstart on a dynamic workflow (#534)` |
| Demo path | `computer-use-demo/` (contains `README.md`, `Dockerfile`, `computer_use_demo/`, `image/`, `pyproject.toml`, `setup.sh`, `tests/`) |
| Default model as stated in README | "The demo now defaults to Claude Opus 4.8 (claude-opus-4-8), the latest model, with adaptive thinking". Also supported with adaptive thinking: Claude Opus 4.7, Opus 4.6, Sonnet 4.6; older models (Opus 4.5, Sonnet 4.5, Sonnet 4, Opus 4, Haiku 4.5) continue with extended thinking and the `str_replace_based_edit_tool`. README also states: "The demo supports every dated version of the Anthropic-defined computer use tools, selectable in the app's sidebar. The sidebar defaults to the version matching the selected model." and that the most recent shape is `computer_toolset_20260801`. |
| Status | Cloned OK, 2026-12-05. |

## 5. SDK versions carrying the computer toolset classes

| Field | Value |
|---|---|
| Source (classes introduced) | Anthropic Claude Platform release notes, "### October 7, 2026" entry (see §3) |
| Access date (UTC) | 2026-12-05 |
| First versions with the classes | Python SDK `1.12.0`, TypeScript SDK `0.132.0` — "add classes, in beta, for the browser use tool and the computer use tool. You subclass one and write one method per tool against your own browser or desktop automation." |
| Class names (official SDK toolsets doc) | Python: `BetaAbstractComputerToolset20260801` (async: `BetaAsyncAbstractComputerToolset20260801`); browser counterpart `BetaAbstractBrowserToolset20260801`. Source: https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-sdk, accessed 2026-12-05: "`BetaAbstractComputerToolset20260801` is the class for the computer use tool." |
| Latest versions checked (UTC 2026-12-05) | Python package `anthropic` **2.17.0** (PyPI `https://pypi.org/pypi/anthropic/json`, `info.version`); JS package `@anthropic-ai/sdk` **1.17.0** (npm registry `https://registry.npmjs.org/@anthropic-ai/sdk`, `dist-tags.latest`). |
| Class presence verified in latest | Python 2.17.0 wheel (`anthropic-2.17.0-py3-none-any.whl`, downloaded to /tmp, no install): 3 `.py` files mention `BetaAbstractComputerToolset20260801`; toolset modules present under `anthropic/lib/tools/_toolsets/` (`_computer.py`, `_computer_inputs.py`, `_computer_results.py`, `_computer_registry.py`) and `anthropic/tools/computer.py`. TypeScript 1.17.0 tarball (from npm registry, extracted to /tmp, no install): `BetaAbstractComputerToolset20260801` present in `package/helpers/beta/toolsets/computer.d.ts`, `computer.d.mts`, `index.d.ts`, `index.d.mts`, `index.mjs`; `package/package.json` version `1.17.0`. |
| Status | Retrieved and verified OK, 2026-12-05. Note the release-notes entry also records Python SDK v1.0 released 2026-08-20 (same week as GA) — the 1.x line predates the toolset classes, which arrived in 1.12.0. |

## 6. OSWorld

| Field | Value |
|---|---|
| Source | GitHub — xlang-ai/OSWorld (v1, cloned to /tmp/osworld, depth 1) and xlang-ai/OSWorld-V2 (v2.1 tag cloned to /tmp/osworld-v2) |
| URLs | https://github.com/xlang-ai/OSWorld ; https://github.com/xlang-ai/OSWorld-V2 |
| Access date (UTC) | 2026-12-05 |
| Release used | **OSWorld 2.1** — clarification: "OSWorld 2.1" is not a separate benchmark. It is the `osworld-v2.1` task release (2026-09-16) of **OSWorld 2.0** (released 2026-06-26, 108 long-horizon tasks), per the OSWorld 2.0 site and the OSWorld-V2 repo. The v1 line (xlang-ai/OSWorld, 369 tasks, OSWorld-Verified) is a different, earlier benchmark and is pinned separately below for reference only. |
| OSWorld-V2 HEAD commit | `3f7bee39938c7fc707b6ce81a682066f9ff813cc` (via `git ls-remote`, 2026-12-05) |
| OSWorld 2.1 tag | `osworld-v2.1` = `3d778a3c9a34a079316f70df023b166700445792`, dated 2026-09-16T17:37:44+00:00, subject "docs: update README for osworld-v2.1 benchmark release and upgrade instructions". Other tags: `v2026.06.24`, `v2026.08.08`. |
| OSWorld v1 HEAD (reference) | `98c0c7082d428ab7c713446b7e740b9c502374d9`, dated 2026-11-29T10:03:36+08:00, subject "Merge pull request #716 from MichaelLui7/fix/are-lists-equal-bijection". Tags in v1 repo: `desktop-env-v1.0.3`, `v0.1.0`, `v0.1.16` — no `2.x` tag exists in the v1 repo. |
| Leaderboard URL | OSWorld 2.0/2.1: https://osworld-v2.xlang.ai/ (leaderboard section on that page; the fetched text shows the leaderboard table headers but the result rows load dynamically — snapshot below records what the static fetch showed). OSWorld v1: https://os-world.github.io/ (verified loading 2026-12-05; states "2026-06-26: OSWorld 2.0 is now available! Please visit OSWorld 2.0 for the latest version" and "2025-07-28: Major Upgrade! OSWorld has been enhanced and is now OSWorld-Verified"). |
| Snapshot date (UTC) | 2026-12-05 |
| Key facts as stated (OSWorld 2.0 site) | "We introduce OSWorld 2.0, a benchmark of 108 long-horizon computer-use workflows spanning everyday and professional tasks. Each task represents a realistic end-to-end workflow that takes human users a median of about 1.6 hours to complete and requires an average of 318 tool calls with Claude Opus 4.7 using maximum thinking, compared with about 30 in OSWorld 1.0." "Under our primary binary-completion metric at 500 steps, Claude Opus 4.8 with maximum thinking and batched tool calls scores best but still completes only 20.6% of tasks at a 54.8% partial score". 108 tasks, 31 self-hosted websites, 69.6% of tasks >1h, >250 average agent steps, 27.25 avg. scoring checkpoints. Paper: arXiv 2606.29537 (v1 2026-06-28). |
| Status | Retrieved OK, 2026-12-05. Caveat: the v2.1 task classes and assets are distributed through gated Hugging Face datasets (`xlangai/osworld_v2_tasks`, `xlangai/osworld_v2_assets_gated`), not in the public repo, so the repo SHA pins the harness/docs only, not the task files themselves. The v2 leaderboard result rows are rendered dynamically and were not captured in the static text fetch — see "Unresolved at freeze". |

## 7a. ScreenSpot-Pro

| Field | Value |
|---|---|
| Source | GitHub — likaixin2000/ScreenSpot-Pro-GUI-Grounding; Hugging Face dataset likaixin/ScreenSpot-Pro; arXiv 2504.07981 |
| URL | https://github.com/likaixin2000/ScreenSpot-Pro-GUI-Grounding |
| Access date (UTC) | 2026-12-05 |
| Version / commit | **No numbered versions exist.** HEAD commit (via `git ls-remote`, 2026-12-05): `0b9125d150399a8ba408731d6c671fa40b0b2941`. Maintainer-dated updates per repo README (secondary summary, klu.ai): 2025-01-04 paper and dataset released; 2025-02-21 projects-using-it list; 2025-05-19 SE-GUI results added. |
| Key facts as stated | 1,581 GUI grounding instructions, each on a unique authentic high-resolution screenshot from 23 professional applications across 5 industries and 3 operating systems; plus a Chinese-instruction variant ScreenSpot-Pro-CN. Paper: "ScreenSpot-Pro: GUI Grounding for Professional High-Resolution Computer Use" (Li et al., arXiv 2504.07981, posted 2025-04-04). Leaderboard: https://gui-agent.github.io/grounding-leaderboard (per the paper and secondary sources; the leaderboard page itself was not fetched in this freeze — see "Unresolved at freeze"). Dataset: https://huggingface.co/datasets/likaixin/ScreenSpot-Pro (1,581 samples). |
| Status | Repo HEAD resolved OK, 2026-12-05. Version is commit-pinned, not release-pinned. |

## 7b. Mind2Web

| Field | Value |
|---|---|
| Source | GitHub — OSU-NLP-Group/Mind2Web; project site osu-nlp-group.github.io/Mind2Web; arXiv 2306.06070 |
| URL | https://github.com/OSU-NLP-Group/Mind2Web |
| Access date (UTC) | 2026-12-05 |
| Version / commit | **No numbered versions exist.** HEAD commit (via `git ls-remote`, 2026-12-05): `33bd95caeee7bba22dd08ecc935845e15c5e5dc7`. |
| Key facts as stated | "Mind2Web contains 2,350 tasks from 137 websites spanning 31 domains"; "the first dataset for developing and evaluating generalist agents for the web that can follow language instructions to complete complex tasks on any website" (NeurIPS 2023). Project-site update log: 2025-03-25 Online-Mind2Web released; 2024-03-18 Multimodal-Mind2Web released; 2023-08-06 fine-tuning code/models for MindAct; 2023-07-03 raw dump released; 2023-06-13 training/test data and codebase released. Related live-web variant: Online-Mind2Web (OSU-NLP-Group/Online-Mind2Web), 300 tasks on 136 live websites. |
| Status | Repo HEAD resolved OK, 2026-12-05. Version is commit-pinned, not release-pinned. |

## 7c. WebArena

| Field | Value |
|---|---|
| Source | GitHub — web-arena-x/webarena; site webarena.dev; arXiv 2307.13854 |
| URL | https://github.com/web-arena-x/webarena |
| Access date (UTC) | 2026-12-05 |
| Version / commit | HEAD commit (via `git ls-remote`, 2026-12-05): `dce04686a56253aefba7b18a4fa0937cf1dc987b`. Tags: `v0.1.0` (`a17bc33620cbcf5103b7fde310a9260d16d6980d`), `v0.2.0` (`e32b71e3f5b2463bb102457591bc06c0f2c93acf`) — latest tag is **v0.2.0**. No tag date was resolved (ls-remote carries no dates); the v0.2.0 tag date is unresolved — see "Unresolved at freeze". |
| Key facts as stated | 812 task examples on self-hosted, reproducible web environments (e-commerce, forums, collaborative software dev, content management). Paper: arXiv 2307.13854, NeurIPS 2024 Oral. Site https://webarena.dev/ verified loading 2026-12-05 (lists WebArena, WebArena-Infinity, VisualWebArena, TheAgentCompany). |
| Status | Repo HEAD and tags resolved OK, 2026-12-05. Failure noted: the repo path `web-arena/web-arena` (as it appears in some older references) does NOT exist — `git ls-remote` returned "Repository not found"; the correct repo is `web-arena-x/webarena`. Fallback used: the `web-arena-x/webarena` path from the benchmark catalog search result. |
| Status | Retrieved OK, 2026-12-05. |

## Unresolved at freeze

- **OSWorld 2.1 leaderboard numbers:** the OSWorld 2.0/2.1 leaderboard at https://osworld-v2.xlang.ai/ renders its result rows dynamically; the static text fetch on 2026-12-05 showed table headers but no scored rows, so no leaderboard score is pinned here. Any score cited later must be re-fetched live (or via the Snorkel AI OSWorld 2.0 leaderboard mirror) and dated at that time. The v2.1 task files themselves are gated Hugging Face datasets, so the repo SHA pins harness/docs only.
- **ScreenSpot-Pro leaderboard snapshot:** https://gui-agent.github.io/grounding-leaderboard was not fetched in this freeze; its contents (and any 2026-09-10 update noted in secondary coverage) are unpinned. The benchmark itself is pinned by repo HEAD commit `0b9125d1`.
- **WebArena v0.2.0 tag date:** tag SHA `e32b71e3` is pinned, but its creation date was not resolved (ls-remote carries no dates and the tag was not cloned). Resolve with a tag clone if the date matters.
- **OSWorld v1 vs v2 naming:** the task brief's "OSWorld 2.1 canonical" is the `osworld-v2.1` task release of OSWorld 2.0 (repo xlang-ai/OSWorld-V2, tag 2026-09-16), NOT a version of the xlang-ai/OSWorld v1 repo (which has no 2.x tag). Both repos are pinned above so the distinction is auditable.
- **No source was unreachable.** Every primary URL in §§1–7 returned content on 2026-12-05 UTC except the bare `.../release-notes` URL, which resolved to the wrong page (System prompts) and was replaced by the canonical `.../release-notes/overview` URL. No claim in this file depends on a stale mirror; the two secondary sources named in §3 are corroboration only. No item is marked [NT].
