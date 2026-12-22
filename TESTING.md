# kidlock validation checklist

Kidlock is a simple **lock ON / lock OFF** toggle. Automated checks verify the
compositor state and registered bind matrix; only a real physical keyboard can
prove end-to-end key delivery/consumption in focused applications.

## Automated checks

### 1. Offline tests — safe anywhere, no Hyprland needed

```bash
python3 tests/test_kidlock.py
```

Uses temporary `HOME` / `XDG_RUNTIME_DIR`, real temporary Unix socket files for
discovery checks, and fake `hyprctl` / `systemctl` / `omarchy*` executables.
It **never** touches the live session, systemd or desktop bar.

**Reference result (2026-12-22, Hyprland 0.57.2 machine):** **27/27 PASS**.
Includes the installed extensionless-generator layout, installing/uninstalling
from inside the plugin directory itself, legacy plugin ID migration, and
marketplace root-layout checks (single root `manifest.json`, lowercase ID, root
`preview.png`, README/LICENSE, no symlinks).

### 2. Live integration — run on Hyprland inside the target session

```bash
./tests/smoke.sh
```

No installation is required. If the `kidlock` submap is not already registered,
the script loads a freshly generated one in the inactive submap and removes it
via `hyprctl reload` on exit. It briefly locks/unlocks for roundtrip checks and
restores the prior safe state in an `EXIT` trap (never leaves a newly added lock
active on test failure). Do **not** type on the physical keyboard during the
~1 second run.

**Reference result (2026-12-22, Hyprland 0.57.2):**

- **9 pass, 0 fail, 1 skip.**
- Verified live: **1,282** `kidlock` binds matching the exact configured
  `(modmask, key)` set, `no_op` consuming binds, typing keys unbound under
  bare/Shift masks, `doctor` passing, zero Hyprland config errors, lock/unlock/
  toggle roundtrips, Waybar JSON states, and emergency unlock from a bare
  `env -i` environment (no `HYPRLAND_INSTANCE_SIGNATURE`, no `XDG_RUNTIME_DIR`,
  no daemon). Cleanup returned to `default` with 0 leftover `kidlock` binds.
- **Why no automated `wtype` typing test?** Older revisions ran `wtype` while
  *unlocked* and counted delivery as a lock test. That was misleading:
  virtual-keyboard protocol input bypasses compositor bind matching here, so
  `wtype` cannot test either lock swallowing or physical pass-through. The
  smoke test now reports this item as **SKIP** honestly.

### 3. Bar plugin checks (Omarchy 4)

```bash
omarchy plugin validate .
omarchy agent look plugin . --set locked=false --set reachable=true
omarchy agent look plugin . --set locked=true  --set reachable=true
```

For deterministic screenshots without a live CLI, pass `--set cliPath=/path/to/fake-kidlock`
pointing to a script that prints `UNLOCKED` or `LOCKED` for `status`.

**Reference result (2026-12-22):** manifest valid; unlocked, locked and
unavailable renders completed without QML errors and were visually checked.

## Manual physical-keyboard checklist (REQUIRED before classroom use)

Install and run `./tests/smoke.sh` first. Then open a text editor or browser
text field, click into it with the mouse, and test **both** LOCK ON and LOCK OFF.

### Typing — must keep working while LOCKED (ON)

| # | Test | Result | Notes |
|---|---|---|---|
| 1 | Letters + numbers (`The quick 123`) | | |
| 2 | Space, Enter, Backspace, Delete (also Shift+Space / Shift+Enter if used by the app) | | |
| 3 | Uppercase via Shift (`ABC`) and Shift symbols (`!@#%?`) | | pure Shift never bound |
| 4 | Punctuation (`.,;/[]-='`) | | |
| 5 | AltGr typing for your layout (e.g. `@`, `€`, `{}`, language characters) | | AltGr = ISO_Level3_Shift / MOD5; report if your layout maps AltGr to Ctrl+Alt |
| 6 | Switch keyboard layout/group (if used) and repeat 1–5 | | base keysym translation check |

### Shortcuts — must be swallowed while LOCKED (ON)

| # | Test | Result | Notes |
|---|---|---|---|
| 7 | `Ctrl+W`, `Ctrl+Q`, `Ctrl+T`, `Ctrl+L`, `Ctrl+N` | | browser/app escapes |
| 8 | `Ctrl+Alt+T` (terminal shortcut) | | |
| 9 | `Alt+F4` (close window) | | |
| 10 | `Alt+Tab` (switch window), then release Alt and check **no app menu bar opened** | | modifier presses themselves are swallowed |
| 11 | `Shift+Esc` (browser task manager / escape variant) and `Ctrl+Shift+Esc` | | |
| 12 | `Super+…` (launcher, workspaces `Super+1..0`, window move) | | default submap binds inactive + Super swallowed |
| 13 | Extra-modifier combos: `Ctrl+Alt+Super+W`, `Ctrl+Shift+Super+Tab`, `Ctrl+Alt+Shift+Super+1` | | all 14 non-pure-Shift modifier masks covered |
| 14 | Bare `Esc`, `Tab`, arrows, `Home`/`End`/`PgUp`/`PgDn`, `F1`–`F12`, `Print` | | follow `BLOCK_*` flags |
| 15 | Dedicated browser/media keys on your keyboard (Back, Forward, Home, Search, Mail) if present | | XF86 navigation/launcher keys blocked under `BLOCK_SYS` |
| 16 | Repeat items 7–15 in both left- and right-hand modifiers (`Ctrl_L/R`, `Alt_L/R`, `Super_L/R`) | | |

### Toggle / lifecycle / recovery

| # | Test | Result | Notes |
|---|---|---|---|
| 17 | Mouse: click, double-click, right-click, scroll, text selection while locked | | mouse untouched by design |
| 18 | Bar left-click: OFF → ON (icon turns red closed-lock, notification, shortcut swallowed) | | |
| 19 | Bar left-click: ON → OFF (icon returns to normal open-lock, shortcut works again) | | |
| 20 | External `kidlock lock` / `unlock` from terminal updates bar icon within ~1.5 s | | |
| 21 | Kill/restart bar or shell while LOCKED → mouse still works, `kidlock unlock` from another shell unlocks | | compositor owns lock, no daemon |
| 22 | While LOCKED, switch to VT with `Ctrl+Alt+F3`, log in as student, run `kidlock unlock`, switch back | | socket auto-discovery works without session env |
| 23 | While LOCKED, run `hyprctl reload` from another shell → remains locked, `kidlock unlock` still unlocks | | reload preserves submap |
| 24 | Logout/login with `KIDLOCK_INITIAL_STATE="UNLOCKED"` → starts OFF | | default |
| 25 | Optional: set `KIDLOCK_INITIAL_STATE="LOCKED"`, run `systemctl --user restart kidlock` → locks; logout/login → starts ON; restore `UNLOCKED` afterwards | | |
| 26 | Second user account / second concurrent session (if applicable) → unaffected | | per-uid socket + `KIDLOCK_USER` check |

Record PASS/FAIL, date, Hyprland version (`hyprctl version | head -n1`), keyboard
layout(s), and notes in the table above or a separate issue/report before using
kidlock in a classroom.
