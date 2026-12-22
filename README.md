# Kidlock — classroom keyboard lock ON/OFF for Omarchy

![Kidlock bar widget in unlocked and locked states](preview.png)

A simple **lock ON / lock OFF** bar button for **Omarchy OS (Wayland + Hyprland)**:

- **Lock ON:** the student keeps typing normally in the assigned app or webpage,
  while Ctrl/Alt/Super shortcuts, window-management bindings, Escape/Tab/
  navigation and other escape keys are swallowed before reaching the app.
- **Lock OFF:** normal keyboard and Hyprland behaviour returns immediately.
- **How you use it:** left-click the lock icon on the bar (or run `kidlock toggle`).
  The mouse always works. No password prompt, no daemon, no root.

- **Plugin ID:** `io.github.jaku8sko.kidlock`
- **Kind:** Omarchy Quickshell `bar-widget` (root `BarWidget.qml`, manifest at repo root)
- **License:** MIT (see [LICENSE](LICENSE))

> **Honesty first:** this is a *shortcut-blocking aid*, not a secure kiosk. A
> knowledgeable user with shell access can turn it off. Read
> [Security limitations](#security-limitations) and complete the
> physical-keyboard checklist in [TESTING.md](TESTING.md) before classroom use.

## Dependencies

Kidlock uses only standard tools already present on Omarchy 4 / Hyprland 0.56+:

| Dependency | Used for | Required? |
|---|---|---|
| Omarchy 4.x + Hyprland 0.56+ with the Lua `hl.*` API (`define_submap`, `dsp.no_op`, `dsp.submap`) | Submap registration and compositor state | **Yes** (tested on Hyprland 0.57.2) |
| `bash` | CLI and install/uninstall scripts | **Yes** (Omarchy default) |
| `python3` (standard library only) | Lua generator, exact bind-matrix check, atomic config edits | **Yes** (Omarchy default) |
| `hyprctl` | Talking to this user's Hyprland instance | **Yes** (installed with Hyprland) |
| JetBrains Mono Nerd Font glyphs | Lock icons in the bar (`BarIconButton` font) | Bundled with Omarchy |
| `omarchy` / `omarchy-shell` | Plugin validation, bar placement, layout cleanup | Recommended (Omarchy 4 default) |
| `systemctl --user` | Optional login autostart and stop-to-unlock | Optional (`--no-autostart` skips enabling) |

No root, no `pip`/`npm` packages, no downloads at install time, and no bundled
binaries. X11, GNOME, KDE and Sway are **not supported**.

## Installation (full setup)

Kidlock has two parts: the Quickshell **bar icon** (QML) and a user-level **lock
engine** (`~/.local/bin/kidlock` plus a generated Hyprland Lua submap and an
optional systemd user unit). `omarchy plugin add` by itself only clones QML into
`~/.config/omarchy/plugins/` — it cannot safely write your Hyprland Lua config —
so the full install is two steps. This is why the plugin needs the marketplace's
manual-installation note rather than a one-click-only install button.

> **Explicit consent — what `./install.sh` changes:**
> By running `install.sh` you agree to it making these user-level changes:
> - copies `bin/kidlock` and `lib/generate_lua.py` to `~/.local/bin/kidlock` and
>   `~/.local/bin/kidlock-generate-lua`;
> - creates `~/.config/kidlock/kidlock.conf` **only if missing** (existing admin
>   config is never overwritten on re-install);
> - writes kidlock's own generated file `~/.config/hypr/kidlock.lua` (atomically);
> - appends one marked line `require("hypr.kidlock")` to
>   `~/.config/hypr/bindings.lua` if an active require is not already present
>   (existing lines and comments are never removed or overwritten);
> - installs `~/.config/systemd/user/kidlock.service` and enables it for
>   `graphical-session.target` unless `--no-autostart` is passed (default login
>   state is **UNLOCKED**, so it does not lock your next login);
> - installs the Quickshell plugin under
>   `~/.config/omarchy/plugins/io.github.jaku8sko.kidlock/` and adds it to your
>   bar through Omarchy's own shell layout API (it also removes the legacy
>   `kidlock.keyboard-lock` dev ID if migrating an older install).

### Option A — via `omarchy plugin add` (git-managed checkout)

Recommended for marketplace users: keeps the plugin directory a real git
checkout managed by Omarchy's plugin tooling, then runs the full setup script.

```bash
omarchy plugin add https://github.com/Jaku8sko/omarchy-kidlock2.git --yes
~/.config/omarchy/plugins/io.github.jaku8sko.kidlock/install.sh
```

`--yes` skips the interactive pre-setup enable prompt; the second command
(`install.sh`, safe to run inside the checkout itself) validates the plugin,
places the bar icon in the centre, installs CLI/Hyprland binds, reloads Hyprland
and runs `kidlock doctor`.

### Option B — plain git clone

```bash
git clone https://github.com/Jaku8sko/omarchy-kidlock2.git
cd omarchy-kidlock2
./install.sh
```

`install.sh` copies the QML plugin into
`~/.config/omarchy/plugins/io.github.jaku8sko.kidlock/`. Flags:
`--with-waybar` (also copy Waybar files), `--no-bar` (skip bar icon),
`--no-autostart` (install unit without enabling login autostart).

The bar icon runs `~/.local/bin/kidlock` by absolute path, so it works even when
`PATH` lacks `~/.local/bin`. For terminal commands, ensure `~/.local/bin` is on
`PATH` (standard on Omarchy) or call `~/.local/bin/kidlock` directly.

### Updating

For the `omarchy plugin add` checkout (Option A):

```bash
omarchy plugin update io.github.jaku8sko.kidlock --yes
~/.config/omarchy/plugins/io.github.jaku8sko.kidlock/install.sh
```

`omarchy plugin update` fast-forwards the QML/git checkout; the second command
re-syncs `~/.local/bin/kidlock` and regenerates Lua while keeping your
`kidlock.conf`. For a plain clone (Option B), pull and re-run `./install.sh`.

## Removal / uninstall

Run Kidlock's uninstaller **before** any manual deletion of its plugin folder
(`omarchy plugin remove` alone only deletes QML files and would leave the
Hyprland `require` hook and CLI behind):

```bash
# Works for Option A (deletes the plugin checkout itself cleanly) and Option B:
~/.config/omarchy/plugins/io.github.jaku8sko.kidlock/uninstall.sh

# Or, from your original git clone (Option B):
./uninstall.sh
```

`uninstall.sh`:

1. Unlocks first while the `kidlock` submap still exists.
2. Stops/disables `kidlock.service`, removes the unit and runs
   `systemctl --user daemon-reload`.
3. Removes **only** Kidlock's bar layout entries (both the current ID and legacy
   dev ID) via shell IPC when the shell is running, or a targeted atomic edit of
   `shell.json` when the shell is offline — never `omarchy bar reset`.
4. Deletes the plugin directory (including `.git` when self-removing an
   `omarchy plugin add` checkout), removes standalone `require("hypr.kidlock")`
   lines from `bindings.lua` (comments and unrelated lines are preserved),
   removes generated `kidlock.lua` and the CLI binaries, and reloads Hyprland.

Kept intentionally for review: `~/.config/kidlock/kidlock.conf` and any optional
Waybar files (`~/.config/waybar/kidlock-*`). Delete them by hand when no longer
wanted.

### Manual install without bar widget or systemd (advanced)

If you only want the CLI and Hyprland submap on stock Hyprland with the Lua API:

```bash
mkdir -p ~/.local/bin ~/.config/kidlock ~/.config/hypr
cp bin/kidlock ~/.local/bin/kidlock
cp lib/generate_lua.py ~/.local/bin/kidlock-generate-lua
chmod +x ~/.local/bin/kidlock ~/.local/bin/kidlock-generate-lua
cp -n config/kidlock.conf ~/.config/kidlock/kidlock.conf
~/.local/bin/kidlock apply-config     # finds sibling generator automatically
```

Add `require("hypr.kidlock")` to whichever Lua file your Hyprland entrypoint
loads (for example `~/.config/hypr/hyprland.lua`), then run
`hyprctl reload && ~/.local/bin/kidlock doctor`.

## Using the lock

### Bar icon (normal path)

- **Left-click** flips **lock ON ⇄ lock OFF**.
- **OFF (unlocked):** open-lock Nerd Font glyph in your bar's normal foreground
  colour. Tooltip: `Keyboard lock is OFF -- click to turn ON`.
- **ON (locked):** closed-lock glyph in your theme's urgent colour (red in most
  themes). Tooltip: `Keyboard lock is ON -- click to turn OFF`.
- **Switching:** briefly dims while `toggle` runs (double-clicks ignored) and
  refreshes state immediately when `toggle` exits. External `kidlock` commands
  are picked up within 1.5 s by polling.
- **Failed toggle:** if `toggle` exits non-zero (e.g. stale binds after a manual
  config edit), the icon **stays dimmed**, shows a retry/diagnostic tooltip and
  sends a desktop notification. Click again to retry.
- **Unreachable:** if Hyprland itself cannot be reached, the icon dims and the
  tooltip explains how to diagnose it.

### Terminal

```bash
kidlock lock          # turn lock ON (idempotent)
kidlock unlock        # turn lock OFF (emergency-safe)
kidlock toggle        # flip ON <-> OFF
kidlock status        # LOCKED or UNLOCKED (reads compositor submap directly)
kidlock status --waybar
kidlock doctor        # full installation/session/bind diagnostics
```

`kidlock status` prints `UNKNOWN` and exits **1** if Hyprland cannot be reached.
`kidlock status --waybar` always prints valid JSON and exits 0, using class
`"unavailable"` when Hyprland is unreachable. `--quiet` on `lock`/`unlock`/
`toggle` suppresses desktop notifications and stdout messages (errors still go
to stderr).

### Waybar (optional, Waybar-based Hyprland systems)

1. Merge `"custom/kidlock"` from `waybar/waybar-module.jsonc` into your Waybar
   config and add `"custom/kidlock"` to `modules-center`.
2. Append `waybar/kidlock.css` to `~/.config/waybar/style.css`.
3. Restart Waybar. Left-click toggles; right-click runs `kidlock unlock`.
   CSS classes: `.unlocked`, `.locked`, `.unavailable`.

## How keyboard filtering works

Kidlock uses Hyprland **submaps**, not an evdev grab or keylogger:

1. `~/.config/hypr/kidlock.lua` defines a **sticky 2-argument** submap:

   ```lua
   hl.define_submap("kidlock", function()
     -- binds mapped to hl.dsp.no_op()
   end)
   ```

   Why no `"reset"` second argument? In Hyprland's Lua API,
   `define_submap("kidlock", "reset", fn)` sets `submapReset` on binds created
   inside `fn`: **the submap exits after the first bind inside it fires**.
   That would drop the lock on the first swallowed shortcut. The 2-argument
   form stays in `kidlock` until explicitly left.

2. Default Hyprland binds (workspaces, launcher, close/move window, Omarchy
   bindings) belong to the default submap (`submap == ""`, printed by
   `hyprctl submap` as `default`) and do not match while in `kidlock` because
   Hyprland matches non-universal binds only in their own submap.

3. Inside `kidlock` (**1,282 binds** with default flags):
   - **All 14 modifier masks containing Ctrl, Alt or Super** (with or without
     Shift, including 3- and 4-modifier combinations) are bound to `no_op` for
     letters, digits, F1–F12, punctuation, special keys and XF86 browser keys.
     Pure `SHIFT` is excluded so uppercase and symbols still type.
   - **Ctrl and Alt key presses themselves** are swallowed even with other
     modifiers already held (and Super too when `BLOCK_SYS=true`). Otherwise an
     app receives a lone Alt press/release after `Alt+Tab` is swallowed and
     opens its menu bar. AltGr (`ISO_Level3_Shift`) is not bound.
   - Configurable **bare / Shift-bare keys** (`BLOCK_*` flags): Escape (+
     Shift+Esc), Tab (+ Shift+Tab), arrows (+ Shift+arrows), Home/End/PgUp/PgDn/
     Insert, F1–F12 (+ Shift+F-keys), Print/Pause/ScrollLock/Menu, and XF86
     browser/launcher keys.
   - **Unbound (flow to the app):** plain letters, digits, space, Enter,
     Backspace, Delete, punctuation, Shift+letter/symbol combinations, AltGr
     typing, and all mouse buttons/scroll.

4. `lock` verifies the compositor's registered `(modmask, key)` set **exactly
   matches** the current config before entering `kidlock`, and verifies the
   submap afterwards. `unlock` dispatches `submap("reset")` and verifies the
   compositor left `kidlock`.

5. **No daemon, no state file:** the compositor's active submap is the sole
   source of truth. Crashing the bar, widget or a terminal cannot wedge input.

## Configuration (`~/.config/kidlock/kidlock.conf`)

Simple `KEY=VALUE` lines, optional matching single/double surrounding quotes,
full-line `#` comments only (no inline comments, no shell code execution).
Both Bash and Python parse it identically. Booleans accept `true/false`, `1/0`,
`yes/no`, `on/off` (case-insensitive); invalid values are rejected.

| Key | Default | Meaning |
|---|---|---|
| `KIDLOCK_ENABLED` | `true` | Master switch for **login autostart** only; manual `lock` and bar clicks still work |
| `KIDLOCK_INITIAL_STATE` | `UNLOCKED` | `LOCKED` or `UNLOCKED` applied by `kidlock boot` at login |
| `KIDLOCK_USER` | *(empty)* | If set, only that real username (`id -un`) may lock/unlock |
| `BLOCK_ESC` | `true` | Bare `Escape` and `Shift+Escape` |
| `BLOCK_TAB` | `true` | Bare `Tab` and `Shift+Tab` |
| `BLOCK_ARROWS` | `true` | Arrows and `Shift`+arrows |
| `BLOCK_NAV` | `true` | Bare `Home`, `End`, `PgUp`, `PgDn`, `Insert` (Shift+Home/End stays available) |
| `BLOCK_FKEYS` | `true` | Bare and `Shift`+`F1`–`F12` |
| `BLOCK_SYS` | `true` | Print/Pause/ScrollLock/Menu (+ Shift), lone Super, XF86 browser/launcher keys |

Ctrl/Alt/Super modifier combos and Ctrl/Alt modifier presses are always part of
the lock, independent of `BLOCK_*`. After editing `BLOCK_*`:

```bash
kidlock apply-config && hyprctl reload
kidlock doctor    # catches forgotten reload (loaded vs config mismatch)
```

## systemd user unit (optional login state)

```bash
systemctl --user start kidlock.service    # apply boot state now (default: UNLOCKED)
systemctl --user stop kidlock.service     # unlock (ExecStop unlock --quiet)
systemctl --user restart kidlock.service  # unlock first, then apply boot state
systemctl --user disable --now kidlock.service
```

Unit is ordered `After=graphical-session.target` and enabled under
`WantedBy=graphical-session.target`. With `KIDLOCK_INITIAL_STATE="LOCKED"`, boot
retries up to 5 s for the compositor socket/binds. If initial locking still
fails, systemd marks the unit **failed** while the session stays **unlocked**
(fail-open). Stopping uses `ExecStop=-...` so logout never fails on it.

## Student-session scope

- Refuses `uid 0` (root) and checks `KIDLOCK_USER` against real `id -un`.
- Talks only to this user's Hyprland socket in `XDG_RUNTIME_DIR/hypr/`.
- From SSH or a VT where `HYPRLAND_INSTANCE_SIGNATURE` is missing/stale, it
  discovers the single instance socket in `XDG_RUNTIME_DIR` (or `/run/user/<uid>`
  if `XDG_RUNTIME_DIR` is unset). An explicit `XDG_RUNTIME_DIR` is respected. If
  multiple instances exist for the same user and none is selected via
  `HYPRLAND_INSTANCE_SIGNATURE`, it refuses to guess.

## Emergency recovery

Mouse input and kernel VT switching are never blocked.

1. **Mouse:** click the bar icon (click again if dimmed).
2. **Shell logged in as the session user** (terminal, SSH or VT):
   `kidlock unlock` — works even without `HYPRLAND_INSTANCE_SIGNATURE` or
   `XDG_RUNTIME_DIR` set.
3. **Kernel VT:** press `Ctrl+Alt+F3`, log in **as the student/session user**
   (root is refused; if logged in as admin run `su - student` first), run
   `kidlock unlock`, then switch back (`Ctrl+Alt+F1`/`F2`, whichever VT runs
   the graphical session).
4. **Active user systemd session:** `systemctl --user stop kidlock.service`.
5. **Direct compositor reset** (with `HYPRLAND_INSTANCE_SIGNATURE` set):
   `hyprctl eval 'hl.dispatch(hl.dsp.submap("reset"))'`. Note `hyprctl reload`
   keeps the active submap, so use `unlock` or step 5 to leave `kidlock`.

## Security limitations (not a secure kiosk)

- **Same-user privilege:** runs as the student user. A student who can reach a
  shell (mouse-opened terminal, SSH, VT) can run `kidlock unlock` or edit config.
  This stops accidental escapes and casual shortcut abuse, not a determined
  attacker with shell access.
- **Virtual keyboards bypass bind matching:** on Hyprland 0.56, virtual-keyboard
  protocol input (`wtype` and on-screen keyboards using that protocol) did not
  trigger compositor binds — neither default binds nor `kidlock` `no_op` binds.
  A user who can run `wtype` could inject shortcuts straight into an app.
- **Kernel-level events:** `Ctrl+Alt+F1`–`F6` VT switching, SysRq and the power
  button operate below Hyprland (VT switching doubles as recovery).
- **Outside bind matching:** xdg GlobalShortcuts, some IME hotkeys, touchpad
  gestures and accessibility tools may not be governed by keybind submaps.
- **Mouse stays free by design:** links, tabs and buttons remain clickable. Use
  browser/OS restrictions if content itself must be locked down.
- **Layouts / AltGr:** binds match base keysyms plus exact modifier masks. AltGr
  (`ISO_Level3_Shift` / `MOD5`) is not bound, but layouts implementing AltGr via
  `Ctrl+Alt` may see AltGr combos blocked by the Ctrl+Alt policy. Non-US layouts
  and layout groups must be checked on a physical keyboard.
- **Other sessions/devices:** other user logins, other seats and SSH sessions
  are unaffected; new keyboards on the same Hyprland seat follow the submap.

## Validation status

Verified for v0.3.0 (2026-12-22, Omarchy 4 / Hyprland 0.57.2):

- **Offline suite — `python3 tests/test_kidlock.py`: 27/27 PASS.** Includes the
  installed extensionless-generator layout, git-checkout self-install/self-
  uninstall, legacy ID migration, and root marketplace layout checks (single
  root manifest, permanent lowercase ID, root preview, README/LICENSE, zero
  symlinks).
- **Live integration — `./tests/smoke.sh`:** passes on Hyprland 0.57.2 in both
  self-registering and pre-registered modes (1,282 exact `(modmask, key)` binds,
  typing non-binds, roundtrips, Waybar JSON, bare-environment `env -i` unlock,
  full cleanup back to `default` with no config errors).
- **Marketplace static validation:** root `manifest.json` passes
  `omarchy plugin validate` and the official marketplace `inspectSubmission`
  compatibility/structure check. The Automated Security Baseline is also run on
  the exact commit; its deterministic report is posted on the submission issue
  (installer and systemd capabilities are expected and flagged for maintainer
  review).
- **Bar UI:** `omarchy plugin validate` passes and `omarchy agent look plugin`
  renders unlocked, locked, unavailable and failed states without QML errors;
  an automated QML left-button press on the installed widget flips
  `locked: false → true → false` cleanly.
- **Still required before classroom reliance:**
  - Physical-keyboard matrix in [TESTING.md](TESTING.md) — `wtype` is *not* a
    valid substitute because virtual-keyboard input bypasses bind matching.
  - Running Waybar (not installed here) and a real student-account login/logout
    cycle on another user account.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `kidlock lock` → “lock precheck failed” | Run `kidlock doctor` to see the specific mismatch. After config edits run `kidlock apply-config && hyprctl reload`. Ensure `require("hypr.kidlock")` is in a loaded Lua config file. |
| Bar icon stays dimmed after click with failure notification | Toggle exited non-zero; read tooltip and run `kidlock doctor`. Fix reported issue, then click again to retry. |
| `kidlock status` prints `UNKNOWN` | Hyprland socket unreachable from that shell. Check you are logged in as the session user; in multi-instance setups set `HYPRLAND_INSTANCE_SIGNATURE`. |
| `lock` says owned by another user | `KIDLOCK_USER` is set in `~/.config/kidlock/kidlock.conf`; update or clear it. |
| Doctor says bind count differs from expected | Run `kidlock apply-config && hyprctl reload` to sync config edits. |
| Typing broken while locked | Click bar icon or run `kidlock unlock` (from VT/SSH works too). Then report `hyprctl -j binds` for submap `kidlock`. |
| Normal Hyprland shortcuts still work while locked | Compositor is not in `kidlock` or binds missing: `hyprctl submap` and `kidlock doctor`. |

## Repository layout

```
manifest.json                  root Omarchy plugin manifest (id io.github.jaku8sko.kidlock)
BarWidget.qml                  root bar-widget entry point
i18n/en.json                   widget tooltip strings
preview.png                    marketplace preview (real widget renders + state summary)
bin/kidlock                    CLI (lock/unlock/toggle/status/boot/apply-config/doctor)
lib/generate_lua.py            KEY=VALUE -> sticky Hyprland Lua submap (stdlib only)
config/kidlock.conf            default admin config (installed only if missing)
systemd/kidlock.service        optional user unit (stop-to-unlock)
waybar/                        optional Waybar custom module + CSS
install.sh / uninstall.sh      user-level setup and complete removal (no root)
tests/test_kidlock.py          offline mocked unit/integration + layout tests
tests/smoke.sh                 self-restoring live Hyprland integration test
TESTING.md                     physical-keyboard checklist
LICENSE                        MIT
```
