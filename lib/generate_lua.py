#!/usr/bin/env python3
"""Generate ~/.config/hypr/kidlock.lua from the admin config file.

Reads a simple KEY=VALUE config and emits a Hyprland Lua module defining a
sticky `kidlock` submap. Every bind in that submap consumes its key with
`no_op`; plain typing keys and Shift are left unbound.

Usage:
    generate_lua.py [--config PATH] [--output PATH | --stdout]

No third-party dependencies; stdlib only.
"""

import argparse
import json
import os
import sys
import tempfile

# Names are XKB keysyms as understood by Hyprland's Lua API. Letter case is
# normalised by Hyprland; physical keys are matched against the base keysym and
# the modifier mask, so Ctrl+W and Ctrl+Shift+W match the "W" entry while bare
# Shift+A stays unbound.
LETTERS = [chr(c) for c in range(ord("A"), ord("Z") + 1)]
DIGITS = [str(d) for d in range(10)]
FKEYS = [f"F{n}" for n in range(1, 13)]
PUNCT = [
    "minus", "equal", "bracketleft", "bracketright", "backslash",
    "semicolon", "apostrophe", "grave", "comma", "period", "slash",
]
COMBO_SPECIAL = [
    "Escape", "Tab", "Return", "BackSpace", "Delete", "Insert",
    "Home", "End", "Prior", "Next", "Left", "Right", "Up", "Down",
    "Print", "Pause", "Menu", "SPACE",
]

# Browser/launcher-style multimedia keys that can navigate or launch apps even
# when no modifier is held.
XF86_KEYS = [
    "XF86Back", "XF86Forward", "XF86HomePage", "XF86Search", "XF86Refresh",
    "XF86Favorites", "XF86Mail", "XF86WWW", "XF86MyComputer", "XF86Calculator",
]

# Every subset of {CTRL, ALT, SUPER, SHIFT} that contains at least one of
# CTRL/ALT/SUPER (14 masks). Hyprland compares modifier masks exactly, so
# omitting a higher-order combination (e.g. Ctrl+Alt+Super+W) lets it through.
# Pure SHIFT is deliberately excluded: Shift+letter/punctuation must type.
MOD_GROUPS = [
    "CTRL",
    "ALT",
    "SUPER",
    "CTRL + ALT",
    "CTRL + SHIFT",
    "CTRL + SUPER",
    "ALT + SHIFT",
    "ALT + SUPER",
    "SUPER + SHIFT",
    "CTRL + ALT + SHIFT",
    "CTRL + ALT + SUPER",
    "CTRL + SHIFT + SUPER",
    "ALT + SHIFT + SUPER",
    "CTRL + ALT + SHIFT + SUPER",
]

# Swallow modifier-key presses themselves (with any already-held modifiers) so
# an app never sees a lone Ctrl/Alt down+up — notably bare-Alt menu activation
# after an Alt+shortcut is swallowed. AltGr (ISO_Level3_Shift) is not listed.
# Super_L/Super_R are added here when BLOCK_SYS is enabled.
MODKEY_SWALLOW_ALWAYS = ["Control_L", "Control_R", "Alt_L", "Alt_R"]
MODKEY_SWALLOW_SYS = ["Super_L", "Super_R"]

# Bare (no Ctrl/Alt/Super) keys gated by config flags. Modifier-only keys are
# handled in MODKEY_SWALLOW_* above so each bind spec is unique.
BARE_GROUPS = {
    "BLOCK_ESC": ["Escape", "SHIFT + Escape"],
    "BLOCK_TAB": ["Tab", "SHIFT + Tab"],
    "BLOCK_ARROWS": [
        "Up", "Down", "Left", "Right",
        "SHIFT + Up", "SHIFT + Down", "SHIFT + Left", "SHIFT + Right",
    ],
    "BLOCK_NAV": ["Home", "End", "Prior", "Next", "Insert"],
    "BLOCK_FKEYS": FKEYS + [f"SHIFT + {key}" for key in FKEYS],
    "BLOCK_SYS": [
        "Print", "Pause", "Scroll_Lock", "Menu",
        "SHIFT + Print", "SHIFT + Pause", "SHIFT + Menu",
        *XF86_KEYS,
    ],
}

DEFAULTS = {
    "BLOCK_ESC": "true",
    "BLOCK_TAB": "true",
    "BLOCK_ARROWS": "true",
    "BLOCK_NAV": "true",
    "BLOCK_FKEYS": "true",
    "BLOCK_SYS": "true",
}

TRUE_VALUES = {"1", "true", "yes", "on"}
FALSE_VALUES = {"0", "false", "no", "off"}


def parse_bool(value):
    text = str(value).strip().lower()
    if text in TRUE_VALUES:
        return True
    if text in FALSE_VALUES:
        return False
    raise ValueError(f"expected true or false, got {value!r}")


def parse_bool_flag(value, name="value"):
    try:
        return parse_bool(value)
    except ValueError as exc:
        raise ValueError(f"invalid {name}: {exc}") from None


def load_conf(path):
    """Parse simple KEY=VALUE lines (blank lines and full-line # comments)."""
    conf = dict(DEFAULTS)
    if not path or not os.path.exists(path):
        return conf
    with open(path, "r", encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key, value = key.strip(), value.strip()
            if (
                len(value) >= 2
                and value[0] == value[-1]
                and value[0] in ("\"", "'")
            ):
                value = value[1:-1]
            if key:
                conf[key] = value
    return conf


def build_tables(conf):
    """Return the four Lua arrays derived from conf (single source of truth)."""
    flags = {
        flag: parse_bool_flag(conf.get(flag, default), flag)
        for flag, default in DEFAULTS.items()
    }
    mod_keys = LETTERS + DIGITS + FKEYS + PUNCT + COMBO_SPECIAL + XF86_KEYS
    modkeys = list(MODKEY_SWALLOW_ALWAYS)
    if flags["BLOCK_SYS"]:
        modkeys.extend(MODKEY_SWALLOW_SYS)
    bare = [
        key
        for flag in sorted(BARE_GROUPS)
        if flags[flag]
        for key in BARE_GROUPS[flag]
    ]
    return {
        "MODS": list(MOD_GROUPS),
        "MOD_KEYS": mod_keys,
        "MODKEYS": modkeys,
        "BARE": bare,
    }


def all_specs(tables):
    """All bind specs in registration order (used for counts and tests)."""
    specs = [
        f"{mod} + {key}"
        for mod in tables["MODS"]
        for key in tables["MOD_KEYS"]
    ]
    specs.extend(tables["MODKEYS"])
    specs.extend(tables["BARE"])
    if len(specs) != len(set(specs)):
        raise RuntimeError("internal error: duplicate bind specifications")
    return specs


def expected_bind_count(conf):
    return len(all_specs(build_tables(conf)))


def lua_string_list(items):
    return "{ " + ", ".join(json.dumps(item) for item in items) + " }"


def generate(conf):
    tables = build_tables(conf)
    # Validate count/uniqueness up front, before emitting anything.
    total = len(all_specs(tables))
    lines = []
    a = lines.append
    a("-- GENERATED by kidlock's generate_lua.py -- DO NOT EDIT BY HAND.")
    a("-- Regenerate with:  kidlock apply-config && hyprctl reload")
    a("-- Source: config/kidlock.conf (BLOCK_* flags).")
    a("")
    a("-- Sticky 2-argument define_submap: kidlock stays active until explicitly")
    a("-- left via submap('reset'). Do NOT pass 'reset' as arg 2: in Hyprland")
    a("-- that sets submapReset on each bind, resetting after the FIRST bind")
    a("-- inside the submap fires (i.e. after the first swallowed shortcut).")
    a("-- Default submap binds do not run here because Hyprland matches binds")
    a("-- by submap unless submap_universal is set.")
    a("")
    a(f"-- Expected binds: {total}.")
    a("hl.define_submap(\"kidlock\", function()")
    a("  local noop = hl.dsp.no_op()")
    a("  local count, failed = 0, 0")
    a("")
    a("  local function swallow(spec, ignore_mods)")
    a("    local opts = { description = \"kidlock: swallow \" .. spec }")
    a("    if ignore_mods then opts.ignore_mods = true end")
    a("    -- hl.bind reports internal errors and returns nil; pcall also")
    a("    -- guards against Lua exceptions. Check both.")
    a("    local ok, handle = pcall(hl.bind, spec, noop, opts)")
    a("    if ok and handle ~= nil then")
    a("      count = count + 1")
    a("    else")
    a("      failed = failed + 1")
    a("    end")
    a("  end")
    a("")
    a(f"  local KIDLOCK_MODS = {lua_string_list(tables['MODS'])}")
    a(f"  local KIDLOCK_MOD_KEYS = {lua_string_list(tables['MOD_KEYS'])}")
    a(f"  local KIDLOCK_MODKEYS = {lua_string_list(tables['MODKEYS'])}")
    a(f"  local KIDLOCK_BARE = {lua_string_list(tables['BARE'])}")
    a("")
    a("  for _, mod in ipairs(KIDLOCK_MODS) do")
    a("    for _, key in ipairs(KIDLOCK_MOD_KEYS) do")
    a("      swallow(mod .. \" + \" .. key, false)")
    a("    end")
    a("  end")
    a("  for _, spec in ipairs(KIDLOCK_MODKEYS) do swallow(spec, true) end")
    a("  for _, spec in ipairs(KIDLOCK_BARE) do swallow(spec, false) end")
    a("")
    a("  if failed > 0 then")
    a("    print(string.format(\"kidlock: WARNING: %d/%d swallow binds failed\", failed, count + failed))")
    a("  else")
    a("    print(string.format(\"kidlock: %d swallow binds registered\", count))")
    a("  end")
    a("end)")
    a("")
    return "\n".join(lines)


def write_atomic(path, text):
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=parent, prefix=".kidlock.lua.", delete=False
        ) as fh:
            tmp_path = fh.name
            fh.write(text)
        os.chmod(tmp_path, 0o644)
        os.replace(tmp_path, path)
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)


def main():
    ap = argparse.ArgumentParser(description="Generate kidlock.lua for Hyprland.")
    ap.add_argument("--config", default=os.path.expanduser("~/.config/kidlock/kidlock.conf"))
    ap.add_argument("--output", default=os.path.expanduser("~/.config/hypr/kidlock.lua"))
    ap.add_argument("--stdout", action="store_true", help="Print Lua to stdout (summary to stderr).")
    args = ap.parse_args()

    try:
        conf = load_conf(args.config)
        text = generate(conf)
        count = expected_bind_count(conf)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"kidlock: ERROR: {exc}", file=sys.stderr)
        return 1

    summary = f"kidlock: {count} swallow binds"
    if args.stdout:
        sys.stdout.write(text)
        print(summary + " (stdout)", file=sys.stderr)
        return 0

    try:
        write_atomic(args.output, text)
    except OSError as exc:
        print(f"kidlock: ERROR: could not write {args.output}: {exc}", file=sys.stderr)
        return 1

    print(f"{summary} -> {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
