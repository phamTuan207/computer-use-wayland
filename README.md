# computer-use-wayland

GUI automation for AI agents on Wayland, targeting Hyprland. One CLI drives a virtual pointer, virtual keyboard, screen capture, Chromium DOM through CDP, and native accessibility through AT-SPI.

The tool makes no model API calls. Commands print bounded JSON. An automation session owns the desktop for one task and cleans up afterwards.

## What it does

- Virtual pointer over a purpose-built Wayland protocol: drag, wheel, multiple buttons.
- Keyboard with grouped modifier chords, `repeat`, `hold_ms`, and explicit compose and literal control for Vietnamese and other IME input.
- Screen capture per window or monitor, with region crop. Captures hide the cursor and clear the session overlay, then wait for compositor presentation acknowledgements before copying pixels.
- Chromium DOM over CDP, with element refs instead of coordinates.
- Native accessibility over AT-SPI.
- App CLIs through vendored CLI-Anything harnesses. When an app ships an agent-native CLI (Obsidian, LibreOffice, GIMP, and the rest of the first-wave list), the agent drives the application backend with `--json` one-shot commands. Verify the backend first, then confirm any visible result with one `observe --window`. See [CLI-Anything](skill/references/cli-anything.md).

Desktop input is GUI-exclusive: one automation session holds the desktop at a time. The pointer is shared, and human input is not blocked.

For predictable tasks, [the agent skill](skill/SKILL.md#batch-first-required) requires one initial model view, one ordered action batch, then final result verification. The executor keeps its own freshness and pointer checks. Read [the batching research](docs/research/2026-10-19-batching-grounding.md) before treating a two-image workflow as an accuracy guarantee.

The driver can mark exact duplicate desktop images with `image_policy: "auto"`, so embeddings reuse a prior visual frame. Native accessibility observations also expose selected and toggled state, so supported controls can be verified without images. See [duplicate image delivery](skill/references/session.md#automatic-duplicate-image-delivery) and [local experiments](docs/research/2026-10-19-adaptive-observation-experiment.md).

## MCP agent integration

Launch the session tool over stdio from any MCP client:

```json
{
  "mcpServers": {
    "computer-use-session": {
      "command": "python3",
      "args": ["/absolute/path/to/this/repo/scripts/mcp_bridge.py"]
    }
  }
}
```

The bridge resolves its sibling `scripts/cu.py` by default. Set `CU_EXECUTABLE` to the absolute path of another checkout's executable file, for example `/absolute/path/to/another/checkout/scripts/cu.py`. The bridge exposes one tool, `computer_use_session`, with operations `start`, `request`, `finish`, and `status`.

Run `python3 scripts/setup.py` first. That does not register the MCP launcher above; each client uses the JSON snippet. One desktop session is controlled at a time per user.

### Environment discovery from a background shell

The CLI and MCP bridge share a resolver for an 18-key Wayland/Hyprland allowlist. It selects the first verified Quickshell donor, then Waybar, Kitty, or Hyprland. Missing values come from another donor only when both donors belong to the same verified session. `GTK_IM_MODULE` is never transferred. An unowned automatic start can recover a stale Hyprland signature. A running task stays pinned to its validated tuple, and an explicit stale tuple is refused. The contract follows the local `gui-envsteal` skill.

## Requirements

Hyprland must be exactly `0.57.2`, with development headers from that release. Setup builds a compositor plugin, so the plugin ABI must match the running compositor. Setup reconstructs the ABI fingerprint from the installed headers and compares it with `hyprctl -j version`. It refuses before building if the two disagree or if `pkg-config --modversion hyprland` is not exactly `0.57.2`. Another Hyprland release needs a rebuild and re-verification. Do not upgrade in place.

These commands must be on `PATH`:

`cc`, `c++`, `pkg-config`, `wayland-scanner`, `rsvg-convert`, `make`, `git`, `hyprctl`, `gsettings`, `grim`, `wtype`

Setup does not install them and does not invoke `sudo`. Install them with your package manager first.

Runtime and native libraries: Python 3 with Pillow, `libwayland-client`, GTK4 and `gtk4-layer-shell` (`pkg-config --exists gtk4-layer-shell-0 gtk4 wayland-client`), `libxkbcommon` for the mouse-modifier helper, and `wayland-protocols` supplying both `stable/presentation-time/presentation-time.xml` and the staging protocol `staging/ext-background-effect/ext-background-effect-v1.xml` for the badge backdrop blur. The staging protocol is required. Without it, `wayland-scanner` fails and the build stops.

Optional: browser control needs Node 22 or newer and Chromium. Native accessibility needs Python GObject/AT-SPI bindings. The safe demo fixture needs GTK bindings.

## Install

```sh
git clone https://github.com/phamTuan207/computer-use-wayland
cd computer-use-wayland
python3 scripts/setup.py \
  --restore-theme YOUR_CURRENT_HYPRLAND_THEME \
  --restore-size YOUR_CURRENT_HYPRLAND_SIZE
python3 scripts/sync-installed.py
python3 scripts/sync-installed.py --check
```

Run setup, then sync the installed package, then check it. Sync is the mandatory final deployment step after every code, native source, or cursor profile change. To restore a prior managed installation, use the absolute snapshot path printed by sync:

```sh
python3 scripts/sync-installed.py --rollback /absolute/path/to/agent-computer-use/backups/sync-...
```

Install the repository-local commit guard once per clone:

```sh
bash scripts/install-git-hooks.sh
```

After any edit to `native/hyprglass-local-optics.lua`, refresh the manifest, run `python3 scripts/check-visuals-manifest.py`, then `python3 scripts/sync-installed.py` and `python3 scripts/sync-installed.py --check`. Commit only after those checks pass. The pre-commit hook enforces this; the check script is the manual form.

Log out and back in once after setup.

The two `--restore-*` values are the Hyprland cursor theme and size in use today. The compositor cannot report them, so declare both here. Setup stores them in the cursor profile and restores the original cursor at the end of every task. If a valid `native/agent-cursor.json` already exists, setup keeps it byte-identical and the flags are unnecessary.

Use the theme and size from the command or configuration that set the Hyprland cursor. GTK settings may differ. If you cannot identify both values, find them before setup. Setup does not infer them from GTK.

Paths: setup uses `~/.config/hypr/hyprland.lua`, your XDG data directory, and `~/.local/bin`. `--hypr-config`, `--data-dir`, and `--bin-dir` override them. Everything else is automatic. Cursor themes always go in `~/.local/share/icons`, independently of `--data-dir`. Setup and the login loader verify the actual libXcursor search path and refuse an `XCURSOR_PATH` override that excludes this directory.

`scripts/setup.py` builds every native component, fetches a pinned Hyprglass commit into an owned temporary directory, builds the liquid glass, installs the library and cursor theme under hash-named immutable paths, writes a private manifest, cursor profile, and startup hook, backs up the Hyprland config before appending one marked managed block, and links `computer-use` into `~/.local/bin`.

Setup never loads a plugin, hot-swaps or unloads one, restarts or logs out, or loads anything inside a `computer-use` session. It refuses to run when `CU_SESSION_TOKEN` is set or a session record is retained. It also refuses unless the plugin inventory is empty or exactly one verified `hyprbars` (`Vaxry`, `1.0`), because editing the config could auto-reload it. The full inventory, including handles, must stay unchanged. Setup holds the session owner lock for the whole run, so an automation cannot start mid-build. On an unsupported version, a missing dependency, an unsupported plugin inventory, or an unreadable config, setup stops with a message.

At the next fresh login, the generated hook verifies the manifest, the pinned optics profile, the installed cursor tree, and the recorded ABI. It also checks that the compositor just started before loading the backend. The optics profile is sourced on each config evaluation only when the accepted glass version is loaded. Glass first-load permits an empty inventory or the same verified `hyprbars`. Cursor first-load requires the accepted glass and optional verified `hyprbars`.

## Defaults after the first login

Every session gets the session pill ("Computer use active"), the liquid glass backdrop, and a native image lease holding the agent cursor on the shared desktop pointer. No flags are needed.

Every session requires a configured, loadable agent cursor and the ready overlay. There is no normal-cursor fallback. The repo CLI reads only its own tree's `native/agent-cursor.json`, never an installed copy.

## Cursor lease and restoration

A task holds a session-owned image lease for its agent cursor. The compositor keeps the exact decoded pixels while the lease socket stays open, and no global theme or GTK setting changes. The profile and asset gate alone are insufficient: the backend must also report idle, and the handshake must confirm the session token before the driver starts. Losing the lease or the overlay stops the session. Normal cleanup stops the driver before releasing the image. If a release cannot be proven, the session record is retained for `computer-use recover`.

Sessions from before the lease backend restore their declared Hyprland and GTK values from the snapshot instead. Compositor restoration is mandatory there; GTK restoration alone does not prove compositor state.

Legacy sessions (snapshots without a lease token) end by restoring the declared Hyprland cursor and recorded GTK values. Those values come only from the two `--restore-*` flags or a profile written by hand. Setup never infers the Hyprland cursor from GTK, and no read-only API reports the compositor's current cursor, so no value is guessed. To keep the profile in your own hands, write `native/agent-cursor.json` before setup and pass no flags:

```json
{"theme":"your-built-theme","size":32,"restore_theme":"your-current-theme","restore_size":24}
```

Use actual current theme and size for restoration. Setup preserves a valid existing profile byte for byte and never rewrites it. Passing the same two values again is accepted; different values are refused. Without a profile and without flags, setup refuses before building anything. A corrupt or unreadable profile fails closed. The fields `theme`, `size`, `restore_theme`, and `restore_size` remain for legacy recovery and setup compatibility. Nothing in setup or the loader resumes input automatically after cancellation.

## Capture fencing

Session captures hide the badge and software cursor, wait for the native presented-frame acknowledgement, take the shot, then show both with another presentation acknowledgement. A cursor command failure prevents the screenshot and ends the driver.

## Existing installations

An existing installation can first-load the new guard through the guarded helper after the pinned Hyprland 0.57.2 ABI check. This path requires the accepted glass plugin and allows the same verified `hyprbars` (`Vaxry`, `1.0`). It refuses an already-loaded cursor backend or any other inventory change, and never unloads or hot-swaps glass. Prepare the matching immutable guard library and login manifest first, then run `scripts/activate-cursor-guard.py LIBRARY --abi ABI_HASH`.

The vendored virtual-keyboard protocol comes from [wtype](https://github.com/atx/wtype/blob/master/protocol/virtual-keyboard-unstable-v1.xml). Its MIT copyright and license are preserved in the XML.

## Quickstart: one session per task

```sh
computer-use session -- your-agent-command --flag
```

Launch inside the session the program responsible for the whole task. Commands it starts inherit the session. An interactive agent that pauses between tool calls speaks JSON lines over the session driver and keeps one stdin handle alive:

```sh
computer-use session -- computer-use session-driver
```

Do not start one session per `act`. The overlay would vanish between commands. The driver protocol is in [usage](skill/references/usage.md#interactive-agent-driver).

## Usage

```sh
computer-use windows --class KNOWN_APP_CLASS --no-titles
computer-use observe --window 0xADDRESS --max-width 1280
computer-use act --observation /tmp/obs.json --actions /tmp/actions.json
computer-use doctor
```

`windows --class` filters by exact, case-sensitive application class. `--no-titles` omits the title field. Both flags are optional. The default maximum width is 960 px; pass `--max-width` for more detail. All matching windows are returned, so verify the intended address before input. Without flags, `windows` keeps the full list and titles.

Desktop `observe` returns screenshot and observation paths. Use coordinates in the returned image. `act` maps them to the desktop and may focus its target. Desktop `observe` leaves focus unchanged unless `--focus` is given. Input commands must run inside a task session; read-only observations may run standalone. `--crop X Y W H` limits the image, and `--settle-ms 600` waits for bounded pixel stability. `settle_stable` does not prove the application finished. Screenshots may contain private data.

Prefer an API or Chromium DOM when available. For desktop work, start with a bounded `observe --crop X Y W H` that includes the target plus enough surrounding label or context to confirm it, whenever the window, semantics, or geometry determine such a crop. Inspect the returned image before choosing coordinates. Expand or re-observe when the target or its context is absent. Use the full view only when no reliable crop can be determined. Never crop past an unseen menu or popup change, and never guess action coordinates. Observe again after geometry, focus, or screen changes. Batch predictable actions.

For ordinary browser text fields, prefer `set_value` plus a check of the app's own result. It is focus-independent but dispatches synthetic, untrusted events. Use browser `fill` only when trusted keyboard behaviour is needed and the target is controlled, then verify with an app-result assertion.

### Browser act

Browser `observe` returns up to 80 interactive elements with refs, visible ones first. Form values are redacted. Screenshots and labels may still contain private data. Use `--max-elements 16` for a smaller response (range 1 to 80), and raise it when a target is missing instead of guessing a ref. Select the exact tab ID and use the snapshot ID returned by `browser observe`.

```sh
computer-use browser start
computer-use browser tabs
computer-use browser observe --target EXACT_TAB_ID
computer-use browser act --target EXACT_TAB_ID --snapshot ID --actions /tmp/actions.json --no-after
```

`--no-after` is opt-in and applies to `act` only. On success the result carries `after_skipped: true` and no fresh snapshot, so the response is smaller. It cannot be combined with `--image`, and the final action must be an `assert` with a condition it evaluates: a string `value` (`""` is allowed), non-empty `text`, or boolean `checked`. Execution failures still try a diagnostic `after` snapshot. Preflight errors happen before input. Because no fresh snapshot comes back, observe again before further input. Desktop `act --no-after` needs an independent app-result check; see [desktop usage](skill/references/usage.md#desktop).

For a task that continues in one panel, use `browser observe --scope '#panel'` and pass `--after-scope '#panel'` to each `browser act` that needs the next refs. Successful results stay within that panel; failures keep the full-page diagnostic. If the panel disappears, observe again. `--after-scope` cannot combine with `--no-after`. See [measured results](docs/optimization-experiments.md#scoped-successful-after-snapshots) for output savings and timing limits.

### Session lifecycle and limits

A top-centre "Computer use active" pill marks agent control. It is click-through, never takes keyboard focus, and is mandatory by default. Startup registers a best-effort physical Escape cancellation binding. If that fails, it logs a warning; explicit cancellation still works. `computer-use cancel` latches cancellation. `finish` requests completion. `resume` is allowed only after an explicit request to continue. Escape cancels and is never an instruction to retry input. Physical keyboards relayed through keyd are included; agent-created virtual keyboards are excluded.

`computer-use stop` waits for owner cleanup and desktop restoration. Every agent must finish the session, confirm the overlay is gone and no session processes remain, and leave the desktop restored. See [shutdown after use](skill/references/session.md#shutdown-after-use-mandatory). `computer-use session --replace -- computer-use session-driver` replaces an old CLI session before launching its driver. Replacement preserves the cancellation latch.

A session shows and restores its visuals without building, downloading, or loading a compositor plugin. Setup prepares the backend and registers the hook; the hook activates it at a fresh login.

Desktop actions re-check window geometry, focus, and screen state before input and may refuse to act on a stale observation. There is no automatic observation, retry, or replay. Cleanup stops the driver group, drains input, releases the cursor lease, and removes the overlay. Failed cleanup retains a session record for `computer-use recover`.

Warm driver loops reuse the Python runtime between requests and one private Node runtime for browser commands, cleaned up at task end. The worker reuses a slot only for a fresh, validated same target. Standalone CLI commands keep their isolated behavior. There is no snapshot caching, no replay, and terminal failures stop the worker.

Unicode and IME limits are real. Desktop `wtype` can lose characters through key collisions, and non-BMP emoji are refused on that route. Use browser `set_value` for ordinary fields, `fill` when trusted input is needed, or an accessibility setter. Native focus checks run between keyboard groups; typing is not bound to a particular window. Details and measured limits are in [optimization experiments](docs/optimization-experiments.md).

## Optional extras

The three visuals above are defaults and need no flags. These paths are for developers.

To build an XCursor theme by hand, run `python3 scripts/build-cursor.py THEME_DIR` (needs Pillow and `rsvg-convert` at build time). To use it instead of the generated theme, place `native/agent-cursor.json` in your CLI tree with the real restoration settings before setup:

```json
{"theme":"your-built-theme","size":32,"restore_theme":"your-current-theme","restore_size":24}
```

Use actual current theme and size for restoration. The session guardian restores them when the task ends. This uses the shared desktop pointer.

`python3 scripts/build.py` regenerates protocol glue from the XML in `native/`, compiles the pointer, then builds the `indicator` and `modifiers` binaries. It downloads nothing and configures no automatic visuals. Standard setup calls it for you.

Standard setup fetches the pinned commit, builds the glass, and registers the login hook. [Liquid glass](docs/liquid-glass.md) documents that backend and the manual build, immutable install, and activation steps.

## Agent skill

`skill/SKILL.md` plus `skill/references/usage.md` are written to be loaded by an agent. Symlink the directory into your agent's skills directory:

```sh
ln -s "$PWD/skill" ~/.config/opencode/skills/computer-use
```

## Layout

| Path | What |
|---|---|
| `scripts/cu.py` | CLI entry point and orchestration |
| `scripts/setup.py` | standard one-command setup and the fresh-login hook |
| `scripts/visuals.py` | fresh-login loader that validates the manifest before activating |
| `scripts/check-visuals-manifest.py` | cheap pin check; fails when the Lua profile hash differs from the manifest |
| `scripts/cdp.mjs` | Chromium CDP backend |
| `scripts/a11y.py` | AT-SPI backend |
| `scripts/cursor_session.py` | session ownership and cleanup recovery |
| `native/` | Wayland pointer protocol and C source |
| `skill/` | agent-facing documentation |
| `tests/` | unit tests and live fixtures |
| `docs/` | measured results and backend notes |

## Testing

```sh
python3 scripts/build.py
python3 -m unittest discover -s tests -p 'test_*.py'
```

Most tests are offline. Live fixtures need a real session; see [testing](docs/testing.md).

## Scope and limits

`completed` reports dispatched actions. It does not confirm an application outcome. This is foreground automation on a live desktop with real applications. Numbers in docs come from specific local runs and are labelled as such.

## License

See `LICENSE`. The vendored protocol XML keeps its upstream MIT notice.
