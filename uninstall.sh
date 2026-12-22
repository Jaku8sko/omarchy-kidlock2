#!/usr/bin/env bash
# uninstall.sh -- unlock, unload widget/service, remove files, reload Hyprland.
# Keeps ~/.config/kidlock/kidlock.conf and optional Waybar files for review.
# Safe to run from a clone or from inside the installed plugin directory itself.

set -uo pipefail

BIN_DIR="${HOME}/.local/bin"
HYPR_DIR="${HOME}/.config/hypr"
PLUGIN_ID="io.github.jaku8sko.kidlock"
LEGACY_PLUGIN_ID="kidlock.keyboard-lock"
PLUGIN_DIR="${HOME}/.config/omarchy/plugins/${PLUGIN_ID}"
LEGACY_PLUGIN_DIR="${HOME}/.config/omarchy/plugins/${LEGACY_PLUGIN_ID}"
SHELL_JSON="${HOME}/.config/omarchy/shell.json"
UNIT_DIR="${HOME}/.config/systemd/user"

log()  { printf 'uninstall: %s\n' "$*"; }
warn() { printf 'uninstall: WARNING: %s\n' "$*" >&2; }

# 1. Unlock FIRST while the kidlock submap still exists -----------------------
if [ -x "${BIN_DIR}/kidlock" ]; then
    "${BIN_DIR}/kidlock" unlock --quiet >/dev/null 2>&1 || true
    log "unlock attempted"
fi
if [ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" ] && command -v hyprctl >/dev/null 2>&1; then
    hyprctl eval 'hl.dispatch(hl.dsp.submap("reset"))' >/dev/null 2>&1 || true
fi

# 2. Stop/disable service, remove unit, reload systemd ------------------------
if command -v systemctl >/dev/null 2>&1; then
    systemctl --user disable --now kidlock.service >/dev/null 2>&1 || true
fi
rm -f "${UNIT_DIR}/kidlock.service"
if command -v systemctl >/dev/null 2>&1; then
    systemctl --user daemon-reload >/dev/null 2>&1 || warn "could not run systemctl --user daemon-reload"
fi
log "service stopped/disabled and unit removed"

# 3. Remove widget layout entries (without resetting user's bar) --------------
pending_ids=""
for id in "${PLUGIN_ID}" "${LEGACY_PLUGIN_ID}"; do
    ipc_ok=0
    if command -v omarchy-shell >/dev/null 2>&1; then
        ipc_result="$(omarchy-shell shell setPluginEnabled "${id}" false 2>/dev/null || true)"
        [ "${ipc_result}" = "ok" ] && ipc_ok=1
    fi
    if [ "${ipc_ok}" -eq 0 ]; then
        pending_ids="${pending_ids} ${id}"
    fi
done

# Only edit shell.json when shell IPC did not handle it (i.e. shell offline).
if [ -n "${pending_ids// /}" ] && command -v python3 >/dev/null 2>&1; then
    # shellcheck disable=SC2086
    python3 - "${SHELL_JSON}" ${pending_ids} <<'PY' || warn "could not clean shell.json layout entries"
import json, os, sys, tempfile

path, ids = sys.argv[1], set(sys.argv[2:])
if not ids or not os.path.isfile(path):
    sys.exit(0)
try:
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
except Exception as exc:
    print(f"uninstall: could not parse {path}: {exc}", file=sys.stderr)
    sys.exit(1)

def item_id(item):
    if isinstance(item, dict):
        return item.get("id")
    return item if isinstance(item, str) else None

def strip_ids(seq):
    if not isinstance(seq, list):
        return seq
    return [item for item in seq if item_id(item) not in ids]

bar = data.get("bar")
if isinstance(bar, dict) and isinstance(bar.get("layout"), dict):
    for section, entries in list(bar["layout"].items()):
        bar["layout"][section] = strip_ids(entries)
if "plugins" in data:
    data["plugins"] = strip_ids(data["plugins"])

parent = os.path.dirname(os.path.abspath(path))
fd, tmp = tempfile.mkstemp(prefix=".shell.json.kidlock.", dir=parent)
try:
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.chmod(tmp, os.stat(path).st_mode & 0o777)
    os.replace(tmp, path)
finally:
    if os.path.exists(tmp):
        os.unlink(tmp)
PY
fi

rm -rf "${PLUGIN_DIR}" "${LEGACY_PLUGIN_DIR}"
log "removed Quickshell plugin files"
if command -v omarchy-shell >/dev/null 2>&1; then
    omarchy-shell shell rescanPlugins >/dev/null 2>&1 || true
fi

# 4. Unhook only standalone require lines for hypr.kidlock --------------------
if [ -f "${HYPR_DIR}/bindings.lua" ] && command -v python3 >/dev/null 2>&1; then
    if python3 - "${HYPR_DIR}/bindings.lua" <<'PY'
import os, re, sys, tempfile

path = sys.argv[1]
pattern = re.compile(r'''^\s*(?:local\s+[A-Za-z_][A-Za-z0-9_]*\s*=\s*)?require\(\s*["']hypr\.kidlock["']\s*\)\s*(?:--.*)?$''')
with open(path, "r", encoding="utf-8") as fh:
    lines = fh.readlines()
kept = [line for line in lines if not pattern.match(line.rstrip("\n"))]
if kept != lines:
    parent = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix=".bindings.lua.kidlock.", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.writelines(kept)
        os.chmod(tmp, os.stat(path).st_mode & 0o777)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
PY
    then
        log "removed kidlock require from bindings.lua (comments/other lines kept)"
    else
        warn "could not update bindings.lua cleanly"
    fi
elif [ -f "${HYPR_DIR}/bindings.lua" ]; then
    sed -i '/^require("hypr\.kidlock")  -- kidlock keyboard-lock submap (managed by install\.sh)[[:space:]]*$/d' "${HYPR_DIR}/bindings.lua" || true
fi

rm -f "${HYPR_DIR}/kidlock.lua"
log "removed generated kidlock.lua"

# 5. CLI + legacy runtime state ----------------------------------------------
rm -f "${BIN_DIR}/kidlock" "${BIN_DIR}/kidlock-generate-lua"
rm -rf "${XDG_RUNTIME_DIR:-${HOME}/.cache}/kidlock"
rm -rf "${HOME}/.cache/kidlock"
log "removed CLI and runtime leftovers"

# 6. Reload Hyprland so the submap definition is fully gone -------------------
if [ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" ] && command -v hyprctl >/dev/null 2>&1; then
    hyprctl reload >/dev/null 2>&1 || warn "hyprctl reload failed"
    sleep 1
    log "current submap after reload: $(hyprctl submap 2>/dev/null | head -n1 || true)"
fi

cat <<EOF

Uninstall complete. Kept for review:
  * ~/.config/kidlock/kidlock.conf
  * ~/.config/waybar/kidlock-* (if --with-waybar was used)
If anything still feels stuck:  hyprctl eval 'hl.dispatch(hl.dsp.submap("reset"))'
EOF
