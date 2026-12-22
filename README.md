# kidlock — classroom keyboard lock ON/OFF for Omarchy

A small, transparent **lock on / lock off** switch for **Omarchy OS (Wayland + Hyprland)**.

- **Lock ON:** a student can keep typing normally in the assigned app or webpage,
  while Ctrl/Alt/Super shortcuts, window-management bindings, Escape/Tab/navigation
  and other escape keys are swallowed before reaching the app.
- **Lock OFF:** normal keyboard and Hyprland behaviour returns immediately.
- **How you use it:** click the lock icon on the bar (or run `kidlock toggle`).
  The mouse always works. No password prompt, no daemon, no root.

> **Honesty first:** this is a *shortcut-blocking aid*, not a secure kiosk. A
> knowledgeable user with shell access can turn it off. Read
> [Security limitations](#security-limitations) and run the physical-keyboard
> checklist in [TESTING.md](TESTING.md) before classroom use.

## Supported environment

| Component | Status |
|---|---|
| Omarchy OS 4.x, Hyprland 0.56+ with Lua API | ✅ primary target (live-tested here on Hyprland 0.57.2) |
| Hyprland `hl.*` Lua API (`define_submap`, `dsp.no_op`, `dsp.submap`) | ✅ required |
| Omarchy Quickshell bar (`bar-widget` plugin) | ✅ native widget included |
| Waybar (`custom/kidlock` module) | ✅ snippet included (config reviewed; not live-tested on a running Waybar here) |
| X11 / GNOME / KDE / Sway | ❌ not supported |

Dependencies: `bash`, `python3` (stdlib only), `hyprctl`, and core Unix tools.
`omarchy` / `omarchy-shell` are used for Quickshell plugin placement and cleanup;
`systemctl --user` is optional for login autostart and stop-to-unlock. **No root
and no extra packages.**

## How keyboard filtering works

The lock uses Hyprland **submaps**, not an evdev grab or keylogger:

1. Generated `~/.config/hypr/kidlock.lua` registers a **sticky 2-argument**
   submap:

   ```lua
   hl.define_submap("kidlock", function()
     -- binds mapped to hl.dsp.no_op()
   end)
   ```

   > Why no `"reset"` second argument? In Hyprland's Lua API the 3-argument form
   > `define_submap("kidlock", "reset", fn)` sets `submapReset` on binds created
   > inside `fn`: **the submap resets after the first bind inside it fires**.
   > For a keyboard lock that would drop the lock on the first swallowed
   > shortcut. The 2-argument form stays in `kidlock` until explicitly left.

2. `kidlock lock` dispatches `hl.dsp.submap("kidlock")` and verifies that
   `hyprctl submap` really reports `kidlock`. Before locking it also verifies
   that the compositor's registered `kidlock` bind set **exactly matches** the
   current config — a missing, stale or partially loaded submap is refused
   rather than giving a half-lock.

3. While the compositor is in `kidlock`:
   - Default Hyprland binds (workspaces, launcher, close/move window, Omarchy
     bindings) belong to the default submap (`submap == ""`, printed as
     `default`) and do not match because Hyprland matches non-universal binds
     only in their own submap.
   - **All 14 modifier masks containing Ctrl, Alt or Super** (with or without
     Shift, including 3- and 4-modifier combinations) are bound to `no_op` for
     letters, digits, F-keys, punctuation, special keys and XF86 browser keys.
     Pure `SHIFT` is deliberately excluded so uppercase/symbols still type.
   - **Ctrl and Alt key presses themselves** are swallowed even when other
     modifiers are already held (and Super too when `BLOCK_SYS=true`). Otherwise
     an app receives a lone Alt press/release after `Alt+Tab` is swallowed and
     opens its menu bar. `AltGr` (`ISO_Level3_Shift`) is not bound.
   - Configurable **bare keys** (`BLOCK_*` flags) are swallowed: Escape (+
     Shift+Esc), Tab (+ Shift+Tab), arrows (+ Shift+arrows), Home/End/PgUp/PgDn/
     Insert, F1–F12 (+ Shift+F-keys), Print/Pause/ScrollLock/Menu, and dedicated
     XF86 browser/launcher keys. With all flags on (default), **1,282 binds**
     are registered in total.
   - Everything else — plain letters, digits, space, Enter, Backspace, Delete,
     punctuation, Shift+letter/symbol combinations, AltGr typing, and all mouse
     buttons/scroll — flows to the focused window normally.

4. `kidlock unlock` dispatches `submap("reset")` and verifies the compositor is
   no longer in `kidlock`.

**No daemon, no state file.** The compositor's active submap is the only source
of truth. Killing the bar, a terminal or the widget cannot wedge input, and
`kidlock unlock` always talks straight to Hyprland.

## Installation

Run as the desktop session user (never with `sudo`):

```bash
./install.sh                 # Quickshell bar icon (Omarchy 4 default) + user service
./install.sh --with-waybar   # also copy Waybar snippet + CSS for manual merging
./install.sh --no-bar        # CLI + Hyprland binds + service only, no bar icon
./install.sh --no-autostart  # install service without enabling login autostart
```

The installer is re-runnable and:

- installs `~/.local/bin/kidlock` and `~/.local/bin/kidlock-generate-lua`;
- creates `~/.config/kidlock/kidlock.conf` (**kept unchanged on re-install**);
- generates `~/.config/hypr/kidlock.lua` atomically and ensures one active
  `require("hypr.kidlock")` line in `~/.config/hypr/bindings.lua` (commented
  mentions are ignored);
- installs the Quickshell plugin, validates its manifest with `omarchy plugin
  validate`, asks the shell to rescan plugins, and runs
  `omarchy bar put kidlock.keyboard-lock --section center` (new placements go to
  centre; an existing placement chosen by you is left alone);
- installs and enables `kidlock.service` under `graphical-session.target`
  (default `KIDLOCK_INITIAL_STATE="UNLOCKED"`, so enabling it does **not** lock
  your next login unless you opt in);
- runs `hyprctl reload` and `kidlock doctor` when inside Hyprland.

The bar widget invokes `~/.local/bin/kidlock` by absolute path, so it works even
if the shell's `PATH` lacks `~/.local/bin`. For terminal commands, make sure
`~/.local/bin` is on your `PATH` (standard on Omarchy) or call it by full path.

### Manual installation (stock Hyprland with the Lua API)

If `~/.config/hypr/bindings.lua` does not exist or is not loaded by your setup:

```bash
mkdir -p ~/.local/bin ~/.config/kidlock ~/.config/hypr
cp bin/kidlock ~/.local/bin/kidlock
cp lib/generate_lua.py ~/.local/bin/kidlock-generate-lua
chmod +x ~/.local/bin/kidlock ~/.local/bin/kidlock-generate-lua
cp -n config/kidlock.conf ~/.config/kidlock/kidlock.conf
~/.local/bin/kidlock apply-config     # finds sibling kidlock-generate-lua automatically
hyprctl reload
kidlock doctor                        # with ~/.local/bin on PATH, or full path
```

Load the generated module from whichever Lua file your Hyprland entrypoint
requires (for example `~/.config/hypr/hyprland.lua`):

```lua
require("hypr.kidlock")
```

`kidlock doctor` checks for Hyprland socket reachability, exact bind coverage,
typing non-bind invariants, and `kidlock`-related `configerrors`.

## Using the lock

### Bar icon (normal path)

- **Left-click** toggles **lock ON ⇄ lock OFF**.
- **Unlocked (OFF):** monochrome open-lock Nerd Font glyph in your bar's normal
  foreground colour. Tooltip: `Keyboard lock is OFF -- click to turn ON`.
- **Locked (ON):** closed-lock glyph highlighted in your theme's urgent colour
  (red in most themes). Tooltip: `Keyboard lock is ON -- click to turn OFF`.
- **Unavailable:** icon dims and tooltip explains how to retry. Clicking retries
  the toggle; the indicator polls every 1.5 s and also refreshes immediately
  after its own toggle command exits, so it cannot race an in-flight toggle.
  If a toggle command itself fails (for example stale binds), the icon stays
  dimmed with a specific retry/diagnostic tooltip and sends a desktop
  notification instead of silently snapping back to looking normal.

### Terminal

```bash
kidlock lock          # lock ON (idempotent)
kidlock unlock        # lock OFF (emergency-safe)
kidlock toggle        # flip ON <-> OFF
kidlock status        # LOCKED or UNLOCKED (reads compositor directly)
kidlock status --waybar
kidlock doctor        # full installation/session/bind diagnostics
```

`kidlock status` prints `UNKNOWN` and exits **1** if Hyprland cannot be reached
(this is what lets the widget dim honestly). `kidlock status --waybar` always
prints valid JSON and exits 0, using class `"unavailable"` if Hyprland is down.

`--quiet` (`lock --quiet`, `unlock --quiet`, `toggle --quiet`) suppresses the
desktop notification and stdout message; errors still go to stderr. The systemd
unit and `boot` use this so login/logout do not pop notifications.

### Waybar (Waybar-based Hyprland systems)

1. Merge the `"custom/kidlock"` object from `waybar/waybar-module.jsonc` into your
   Waybar config and add `"custom/kidlock"` to `modules-center`.
2. Append `waybar/kidlock.css` to `~/.config/waybar/style.css`.
3. Restart Waybar. Left-click toggles; right-click runs `kidlock unlock`
   unconditionally. CSS classes: `.unlocked`, `.locked`, `.unavailable`.

## Configuration (`~/.config/kidlock/kidlock.conf`)

Format is simple `KEY=VALUE`: optional single/double surrounding quotes,
full-line `#` comments, no shell code execution. Inline `#` comments after values
are not supported. Both `kidlock` (Bash) and `generate_lua.py` (Python) use the
same parser rules. Booleans accept `true/false`, `1/0`, `yes/no`, `on/off`
(case-insensitive); invalid values are rejected with an error.

| Key | Default | Meaning |
|---|---|---|
| `KIDLOCK_ENABLED` | `true` | Master switch for **login autostart** only; manual `lock` and bar clicks still work |
| `KIDLOCK_INITIAL_STATE` | `UNLOCKED` | `LOCKED` or `UNLOCKED` applied by `kidlock boot` at login |
| `KIDLOCK_USER` | *(empty)* | If set (e.g. `"student"`), only that real login name (`id -un`, not spoofable via `USER=...`) may lock/unlock |
| `BLOCK_ESC` | `true` | Bare `Escape` and `Shift+Escape` |
| `BLOCK_TAB` | `true` | Bare `Tab` and `Shift+Tab` |
| `BLOCK_ARROWS` | `true` | Arrows and `Shift`+arrows |
| `BLOCK_NAV` | `true` | Bare `Home`, `End`, `PgUp`, `PgDn`, `Insert` (Shift+Home/End selection stays available) |
| `BLOCK_FKEYS` | `true` | Bare and `Shift`+`F1`–`F12` |
| `BLOCK_SYS` | `true` | Print/Pause/ScrollLock/Menu (+ Shift variants), lone Super, XF86 browser/launcher keys |

Modifier combos with Ctrl/Alt/Super (and Ctrl/Alt modifier-key presses) are
always part of the lock and are not toggled by `BLOCK_*`.

After changing `BLOCK_*` flags:

```bash
kidlock apply-config && hyprctl reload
kidlock doctor    # confirms loaded binds match config; catches forgotten reload
```

## Login autostart / systemd user unit

```bash
systemctl --user start kidlock.service    # apply initial state now (default: stay unlocked)
systemctl --user stop kidlock.service     # unlock (ExecStop runs unlock --quiet)
systemctl --user restart kidlock.service  # stop unlocks first, then boot applies config
systemctl --user disable --now kidlock.service
```

The unit runs `After=graphical-session.target` with
`WantedBy=graphical-session.target` so Hyprland is normally up first. For
`KIDLOCK_INITIAL_STATE="LOCKED"`, `boot` retries for up to 5 seconds in case the
compositor socket/binds are still appearing. If locking still fails, the unit is
reported **failed** by systemd while your session remains safely **unlocked**
(fail-open). Stopping the unit never fails logout because `ExecStop=` uses `-`
and unlock is best-effort.

## Student-session scope

- Runs as your normal user, never root (`kidlock` refuses `uid 0`).
- `hyprctl` connects to this user's Hyprland socket under
  `XDG_RUNTIME_DIR/hypr/`; another user's session or another seat is untouched.
- Inside the graphical session, `HYPRLAND_INSTANCE_SIGNATURE` is used. From an
  SSH or VT shell where it is missing (or stale after a compositor restart),
  `kidlock` finds this user's instance socket in `XDG_RUNTIME_DIR` (or standard
  `/run/user/<uid>` when `XDG_RUNTIME_DIR` was unset).
- An explicit `XDG_RUNTIME_DIR` is respected for session isolation. If multiple
  Hyprland instances for the same user exist and none is explicitly selected,
  `kidlock` refuses to guess rather than unlocking the wrong session.

## Emergency / admin recovery

The keyboard lock **never** blocks mouse clicks or kernel VT switching.

1. **Mouse:** click the bar lock icon. If the icon looks dimmed, click again.
2. **Any shell logged in as the session user** (terminal, SSH, or VT):
   ```bash
   kidlock unlock
   ```
   Works even with no `HYPRLAND_INSTANCE_SIGNATURE` or `XDG_RUNTIME_DIR` set.
3. **Kernel virtual terminal (cannot be blocked by Hyprland):** press
   `Ctrl+Alt+F3`. Log in **as the student/session user** (root is refused by
   kidlock; if you log in as admin, run `su - student` first). Run
   `kidlock unlock`, then switch back to your graphical VT (`Ctrl+Alt+F1` or
   `F2`, whichever runs your graphical session).
4. **From an active user session bus:**
   `systemctl --user stop kidlock.service` (its `ExecStop` unlocks).
5. **Direct compositor reset (inside the session or with `HYPRLAND_INSTANCE_SIGNATURE` set):**
   `hyprctl eval 'hl.dispatch(hl.dsp.submap("reset"))'`, then `hyprctl reload`
   if binds were broken. `hyprctl reload` keeps the current submap, so step 5
   (or `kidlock unlock`) is what actually exits `kidlock`.

## Uninstall

```bash
./uninstall.sh
```

It unlocks first while the submap still exists, stops/disables the unit and runs
`systemctl --user daemon-reload`, removes only kidlock's bar layout entry (via
shell IPC while the shell runs, or an atomic targeted edit of `shell.json` when
the shell is offline — never `omarchy bar reset`), removes the plugin directory,
removes only standalone `require(... "hypr.kidlock")` lines from `bindings.lua`
(comments and other lines are untouched), removes the CLI/generated Lua/legacy
runtime leftovers, and reloads Hyprland.

Your `~/.config/kidlock/kidlock.conf` and optional Waybar files are kept for
review; delete them by hand if unwanted.

## Security limitations (not a secure kiosk)

- **Same-user privilege:** the lock runs as the student user. A student who can
  reach a shell (mouse-opened terminal, SSH, another VT) can run `kidlock unlock`
  or edit config. This stops *accidental* escapes and casual shortcut abuse,
  not a determined user.
- **Virtual keyboards bypass compositor bind matching.** On Hyprland 0.56 it was
  verified that keys injected via the virtual-keyboard protocol (`wtype`, and
  on-screen keyboards using that protocol) do not trigger compositor binds —
  neither default binds nor kidlock's `no_op` binds. A user able to run `wtype`
  could inject Ctrl+W straight into an app. Don't provide shell access or
  virtual-keyboard tools in strict environments.
- **Kernel-level events:** `Ctrl+Alt+F1`–`F6` VT switching, SysRq, and power
  button handling happen below Hyprland and remain active (VT switching is also
  your recovery path).
- **Outside bind matching:** xdg GlobalShortcuts, some IME hotkeys, touchpad
  gestures, accessibility features, and remapping tools are not guaranteed to
  be submap binds.
- **Mouse stays free by design:** students can click links/tabs/buttons in the
  open app or on screen. Use browser/OS restrictions if content itself must be
  locked down.
- **Keyboard layouts:** binds use base keysyms plus exact modifier masks. AltGr
  (`ISO_Level3_Shift` / `MOD5`) is intentionally not bound, and layouts where
  AltGr is implemented via `Ctrl+Alt` instead of `MOD5` may see AltGr combos
  blocked by the `Ctrl+Alt` policy. Non-US layouts and layout-group switching
  must be checked on a physical keyboard (`TESTING.md`).
- **Other devices/sessions:** newly plugged-in keyboards on the same seat follow
  the compositor submap, but other logins/seats, SSH sessions, and non-Hyprland
  sessions are unaffected.

For real kiosk enforcement use a dedicated locked-down account, disabled VTs,
polkit restrictions, no shell/virtual-keyboard tools, and a kiosk compositor
setup. Kidlock is one layer, not the wall.

## Validation status

Verified on this checkout (v0.2.0, 2026-12-22, Omarchy 4 / Hyprland 0.57.2):

- **Offline suite — `python3 tests/test_kidlock.py`: 25/25 PASS.** Covers Lua
  generation/uniqueness, all 14 modifier masks, flag toggling, shared config
  parser and invalid booleans, pure `--stdout` output, atomic writes, mocked
  lock/unlock/toggle/status, compositor-down `UNKNOWN` vs Waybar JSON, silent
  and failed dispatch handling, partial-bind lock refusal, socket discovery
  and multi-instance/session scoping, real-uid owner/root checks, exact
  `doctor` matrix and stale-config detection, `boot` retries and settings,
  installer idempotence + generator lookup without PATH, the **installed**
  extensionless-generator `doctor`/`lock`/`unlock` layout, clean uninstall
  (both shell IPC and offline `shell.json` paths), and `systemd-analyze verify`.
- **Live integration — `./tests/smoke.sh`: 9 PASS, 0 FAIL, 1 SKIP.** Registered
  all **1,282** binds temporarily on Hyprland 0.57.2 and verified exact
  `(modmask, key)` set, `no_op` + consuming flags, no bare/Shift typing-key
  binds, no config errors, lock/unlock/toggle roundtrips, Waybar JSON, and
  emergency unlock from `env -i` with only `HOME` and `PATH`. Cleanup verified
  return to `default` with 0 leftover `kidlock` binds. The 1 SKIP is the
  physical-keyboard matrix, reported explicitly (no bogus `wtype` pass).
- **Bar widget:** `omarchy plugin validate` passes; `omarchy agent look plugin`
  rendered unlocked, locked and unavailable states with no QML errors; images
  were visually inspected (Nerd Font lock icons, theme/urgent colours, dimmed
  unavailable state).
- **Not yet verified:**
  - **Physical-keyboard matrix (`TESTING.md` items 1–14): NOT RUN — REQUIRED
    before classroom use.** `wtype` is *not* used as a substitute because
    virtual-keyboard input bypasses bind matching.
  - Running Waybar instance (Waybar is not installed here; CLI JSON states were
    tested).
  - Real login/logout autostart cycle on a student account and second-user
    coexistence (covered by unit/mock checks, not a second live seat).

## Known limitations / troubleshooting

- Hyprland Lua API only; `hyprctl reload` re-registers binds and **keeps** the
  active submap. Reload after a broken manual config edit can drop binds —
  `kidlock doctor` catches missing/stale binds, and `lock` refuses to enter a
  partial submap.
- Bar icon syncs within 1.5 s for external CLI changes, immediately after its
  own click.

| Symptom | Fix |
|---|---|
| `kidlock lock` → “lock precheck failed” | Read the specific first-line reason (`kidlock doctor` prints it too). Usually config changed without reloading: run `kidlock apply-config && hyprctl reload`. If `bindings.lua` was missing at install, add `require("hypr.kidlock")` to your loaded Hyprland Lua entrypoint first. |
| Bar click dims icon and shows a “did not switch” notification | The toggle command exited non-zero; the icon now stays dimmed so the failure is visible. Click to retry, or run `kidlock doctor` to see the exact cause. |
| Bar icon dimmed / tooltip says unavailable | Click it to retry. If it stays dimmed, run `kidlock doctor` — Hyprland or the IPC socket is unreachable. |
| `kidlock status` prints `UNKNOWN` (exit 1) | Compositor socket not reachable from that shell. Inside a multi-instance setup set `HYPRLAND_INSTANCE_SIGNATURE`; from SSH/VT ensure you are logged in as the session user. |
| `lock` says owned by another user | `KIDLOCK_USER` in `~/.config/kidlock/kidlock.conf` pins a username; fix it or clear it for this user. |
| Doctor says count differs from expected | Config changed without applying, or binds not reloaded. Run `kidlock apply-config && hyprctl reload`. |
| Normal typing broken while locked | Run `kidlock unlock` immediately (or bar click), then `hyprctl -j binds` to find any custom bind in submap `kidlock` and report it. Kidlock itself never binds bare/Shift typing keys. |
| `hyprctl configerrors` mentions kidlock | Run `kidlock apply-config`, ensure only one active `require("hypr.kidlock")` exists, then `hyprctl reload`. |

## Files

```
bin/kidlock                         CLI (lock/unlock/toggle/status/boot/apply-config/doctor)
lib/generate_lua.py                 KEY=VALUE -> sticky Hyprland Lua submap (stdlib only)
config/kidlock.conf                 admin config defaults
systemd/kidlock.service             user unit: optional boot state, stop-to-unlock
quickshell/kidlock.keyboard-lock/   native Omarchy bar icon (manifest, QML, i18n/en.json)
waybar/                             Waybar custom-module snippet + CSS
install.sh / uninstall.sh           user-level install and clean removal
tests/test_kidlock.py               offline mocked unit/integration tests (no session needed)
tests/smoke.sh                      self-restoring live Hyprland integration checks
TESTING.md                          manual physical-keyboard checklist
LICENSE                             MIT
```
