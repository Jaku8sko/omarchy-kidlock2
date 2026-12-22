#!/usr/bin/env bash
# install.sh -- install kidlock's CLI, Hyprland submap binds, bar icon and user unit.
# Re-runnable: keeps kidlock.conf, avoids duplicate require lines, and handles
# both a git-cloned repo and a plugin checkout in ~/.config/omarchy/plugins/<id>.

set -euo pipefail

WITH_WAYBAR=0
WITH_BAR=1
WITH_AUTOSTART=1
for arg in "$@"; do
    case "${arg}" in
        --with-waybar)   WITH_WAYBAR=1 ;;
        --no-bar)        WITH_BAR=0 ;;
        --no-autostart)  WITH_AUTOSTART=0 ;;
        -h|--help)
            cat <<'EOF'
Usage: ./install.sh [--with-waybar] [--no-bar] [--no-autostart]
  (default)       install CLI, config, Lua binds, Quickshell bar icon, user service
  --with-waybar   also copy Waybar snippet + CSS (merged manually)
  --no-bar        do not install/place the Quickshell bar icon
  --no-autostart  install user service but do not enable it at login
EOF
            exit 0
            ;;
        *) echo "install: ERROR: unknown flag: ${arg}" >&2; exit 2 ;;
    esac
done

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="${HOME}/.local/bin"
CONF_DIR="${HOME}/.config/kidlock"
HYPR_DIR="${HOME}/.config/hypr"
PLUGIN_ID="io.github.jaku8sko.kidlock"
LEGACY_PLUGIN_ID="kidlock.keyboard-lock"
PLUGIN_DIR="${HOME}/.config/omarchy/plugins/${PLUGIN_ID}"
LEGACY_PLUGIN_DIR="${HOME}/.config/omarchy/plugins/${LEGACY_PLUGIN_ID}"
SHELL_JSON="${HOME}/.config/omarchy/shell.json"
UNIT_DIR="${HOME}/.config/systemd/user"

log()  { printf 'install: %s\n' "$*"; }
warn() { printf 'install: WARNING: %s\n' "$*" >&2; }
die()  { printf 'install: ERROR: %s\n' "$*" >&2; exit 1; }

clean_shell_json_offline() {
    # Used ONLY when shell IPC failed (shell offline), so we never race a live shell.
    command -v python3 >/dev/null 2>&1 || return 0
    python3 - "${SHELL_JSON}" "$@" <<'PY' || warn "could not clean stale layout entries in shell.json"
import json, os, sys, tempfile

path, ids = sys.argv[1], set(sys.argv[2:])
if not ids or not os.path.isfile(path):
    sys.exit(0)
with open(path, "r", encoding="utf-8") as fh:
    data = json.load(fh)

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
}

# 0. Preflight ---------------------------------------------------------------
command -v python3 >/dev/null 2>&1 || die "python3 not found (required by the lua generator and layout cleanup)"
if [ "$(id -u)" -eq 0 ]; then
    die "do not run as root; install as the desktop session user"
fi

if command -v hyprctl >/dev/null 2>&1; then
    HYPR_VER="$(hyprctl version 2>/dev/null | head -n1 | grep -oE '[0-9]+\.[0-9]+' | head -n1 || true)"
    if [ -n "${HYPR_VER}" ]; then
        log "Hyprland ${HYPR_VER} detected"
        case "${HYPR_VER}" in
            0.5[6-9]*|0.[6-9]*|[1-9]*) ;;
            *) warn "Hyprland ${HYPR_VER} predates the Lua API this plugin needs (0.56+); doctor will fail until updated" ;;
        esac
    fi
else
    warn "hyprctl not found -- installing files only"
fi
[ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" ] || warn "not inside a Hyprland session -- installing files; reload inside Hyprland later"

# 1. CLI + generator ---------------------------------------------------------
mkdir -p "${BIN_DIR}"
cp "${SRC}/bin/kidlock" "${BIN_DIR}/kidlock"
chmod 0755 "${BIN_DIR}/kidlock"
cp "${SRC}/lib/generate_lua.py" "${BIN_DIR}/kidlock-generate-lua"
chmod 0755 "${BIN_DIR}/kidlock-generate-lua"
log "installed ${BIN_DIR}/kidlock"
case ":${PATH}:" in
    *":${BIN_DIR}:"*) ;;
    *) warn "${BIN_DIR} is not on PATH for your terminal (the bar icon uses an absolute path and works anyway)" ;;
esac

# 2. Config (never overwrite) ------------------------------------------------
mkdir -p "${CONF_DIR}"
if [ -f "${CONF_DIR}/kidlock.conf" ]; then
    log "kept existing ${CONF_DIR}/kidlock.conf"
else
    cp "${SRC}/config/kidlock.conf" "${CONF_DIR}/kidlock.conf"
    chmod 0644 "${CONF_DIR}/kidlock.conf"
    log "installed ${CONF_DIR}/kidlock.conf"
fi

# 3. Hyprland Lua binds -------------------------------------------------------
mkdir -p "${HYPR_DIR}"
python3 "${SRC}/lib/generate_lua.py" --config "${CONF_DIR}/kidlock.conf" --output "${HYPR_DIR}/kidlock.lua" >/dev/null
REQUIRE_LINE='require("hypr.kidlock")  -- kidlock keyboard-lock submap (managed by install.sh)'
if [ -f "${HYPR_DIR}/bindings.lua" ]; then
    if grep -Eq "^[[:space:]]*require\(['\"]hypr\.kidlock['\"]" "${HYPR_DIR}/bindings.lua"; then
        log "bindings.lua already requires hypr.kidlock"
    else
        printf '\n%s\n' "${REQUIRE_LINE}" >> "${HYPR_DIR}/bindings.lua"
        log "appended require to ${HYPR_DIR}/bindings.lua"
    fi
else
    warn "no ${HYPR_DIR}/bindings.lua -- add require(\"hypr.kidlock\") to your Hyprland Lua entrypoint"
fi

# 4. Quickshell bar icon + legacy ID migration --------------------------------
if [ "${WITH_BAR}" -eq 1 ]; then
    # Remove the pre-marketplace plugin ID so migration never leaves two icons.
    legacy_ipc=0
    if command -v omarchy-shell >/dev/null 2>&1; then
        legacy_res="$(omarchy-shell shell setPluginEnabled "${LEGACY_PLUGIN_ID}" false 2>/dev/null || true)"
        [ "${legacy_res}" = "ok" ] && legacy_ipc=1
    fi
    rm -rf "${LEGACY_PLUGIN_DIR}"
    if [ "${legacy_ipc}" -eq 0 ]; then
        clean_shell_json_offline "${LEGACY_PLUGIN_ID}"
    fi

    mkdir -p "${PLUGIN_DIR}/i18n"
    src_phys="$(cd "${SRC}" && pwd -P)"
    dst_phys="$(cd "${PLUGIN_DIR}" && pwd -P)"
    if [ "${src_phys}" != "${dst_phys}" ]; then
        cp "${SRC}/manifest.json" "${PLUGIN_DIR}/manifest.json"
        cp "${SRC}/BarWidget.qml" "${PLUGIN_DIR}/BarWidget.qml"
        cp "${SRC}/i18n/en.json" "${PLUGIN_DIR}/i18n/en.json"
    else
        log "running inside plugin directory ${PLUGIN_DIR}; plugin files already in place"
    fi
    log "Quickshell plugin ready -> ${PLUGIN_DIR}"

    if command -v omarchy >/dev/null 2>&1; then
        omarchy plugin validate "${PLUGIN_DIR}" >/dev/null \
            || die "installed plugin manifest failed validation: ${PLUGIN_DIR}"
    fi
    if command -v omarchy-shell >/dev/null 2>&1; then
        omarchy-shell shell rescanPlugins >/dev/null 2>&1 || true
    fi
    if command -v omarchy >/dev/null 2>&1 && [ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]; then
        placed=0
        # rescanPlugins scans asynchronously; retry briefly until plugin is known.
        for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do
            if omarchy bar put "${PLUGIN_ID}" --section center >/dev/null 2>&1; then
                placed=1
                break
            fi
            sleep 0.25
        done
        if [ "${placed}" -eq 1 ]; then
            log "widget is on the bar (new placements use centre; existing placement kept)"
        else
            warn "could not auto-place widget; run: omarchy bar put ${PLUGIN_ID} --section center"
        fi
    else
        log "inside Hyprland, place with: omarchy bar put ${PLUGIN_ID} --section center"
    fi
fi

# 5. Waybar files (opt-in) ----------------------------------------------------
if [ "${WITH_WAYBAR}" -eq 1 ]; then
    mkdir -p "${HOME}/.config/waybar"
    cp "${SRC}/waybar/waybar-module.jsonc" "${HOME}/.config/waybar/kidlock-module.jsonc"
    cp "${SRC}/waybar/kidlock.css" "${HOME}/.config/waybar/kidlock.css"
    log "installed Waybar snippet + css (merge manually; see README)"
fi

# 6. systemd user unit --------------------------------------------------------
mkdir -p "${UNIT_DIR}"
cp "${SRC}/systemd/kidlock.service" "${UNIT_DIR}/kidlock.service"
if command -v systemctl >/dev/null 2>&1; then
    if systemctl --user daemon-reload 2>/dev/null; then
        if [ "${WITH_AUTOSTART}" -eq 1 ]; then
            if systemctl --user enable kidlock.service >/dev/null 2>&1; then
                log "enabled kidlock.service (default login state: UNLOCKED)"
            else
                warn "could not enable kidlock.service; enable later with systemctl --user enable kidlock.service"
            fi
        fi
    else
        warn "no user systemd bus; unit installed at ${UNIT_DIR}/kidlock.service"
    fi
fi

# 7. Load binds + verify ------------------------------------------------------
if [ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" ] && command -v hyprctl >/dev/null 2>&1; then
    if hyprctl reload >/dev/null 2>&1; then
        sleep 1
        log "reloaded Hyprland config"
        export PATH="${BIN_DIR}:${PATH}"
        if kidlock doctor; then
            log "doctor: all checks pass"
        else
            warn "doctor reported problems (see above)"
        fi
    else
        warn "hyprctl reload failed; run 'hyprctl reload' manually"
    fi
fi

cat <<EOF

Done. Lock is a simple ON/OFF switch:
  * Click the lock icon on the bar to turn keyboard lock ON or OFF.
  * Or run:  kidlock lock   /   kidlock unlock   /   kidlock toggle
  * Emergency unlock from any shell, SSH, or VT (logged in as this user):
      kidlock unlock
  * Remove with: ~/.config/omarchy/plugins/${PLUGIN_ID}/uninstall.sh (or ./uninstall.sh from a clone)
  * Read README.md security limitations and TESTING.md before classroom use.
EOF
