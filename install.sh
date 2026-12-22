#!/usr/bin/env bash
# install.sh -- install kidlock for the current user (no root required).
# Re-runnable: keeps kidlock.conf, avoids duplicate require lines, and leaves
# an already-placed bar widget where the user put it.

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
PLUGIN_DIR="${HOME}/.config/omarchy/plugins/kidlock.keyboard-lock"
UNIT_DIR="${HOME}/.config/systemd/user"

log()  { printf 'install: %s\n' "$*"; }
warn() { printf 'install: WARNING: %s\n' "$*" >&2; }
die()  { printf 'install: ERROR: %s\n' "$*" >&2; exit 1; }

# 0. Preflight ---------------------------------------------------------------
command -v python3 >/dev/null 2>&1 || die "python3 not found (required by the lua generator)"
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

# 4. Quickshell bar icon ------------------------------------------------------
if [ "${WITH_BAR}" -eq 1 ]; then
    mkdir -p "${PLUGIN_DIR}"
    cp "${SRC}/quickshell/kidlock.keyboard-lock/manifest.json" "${PLUGIN_DIR}/manifest.json"
    cp "${SRC}/quickshell/kidlock.keyboard-lock/BarWidget.qml" "${PLUGIN_DIR}/BarWidget.qml"
    mkdir -p "${PLUGIN_DIR}/i18n"
    cp "${SRC}/quickshell/kidlock.keyboard-lock/i18n/en.json" "${PLUGIN_DIR}/i18n/en.json"
    log "installed Quickshell widget -> ${PLUGIN_DIR}"

    if command -v omarchy >/dev/null 2>&1; then
        omarchy plugin validate "${PLUGIN_DIR}" >/dev/null \
            || die "installed plugin manifest failed validation: ${PLUGIN_DIR}"
    fi
    if command -v omarchy-shell >/dev/null 2>&1; then
        # Make a newly-copied third-party plugin known to the running shell.
        omarchy-shell shell rescanPlugins >/dev/null 2>&1 || true
    fi
    if command -v omarchy >/dev/null 2>&1 && [ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]; then
        if omarchy bar put kidlock.keyboard-lock --section center >/dev/null 2>&1; then
            log "widget is on the bar (new installs use centre; existing placement kept)"
        else
            warn "could not auto-place widget; run: omarchy bar put kidlock.keyboard-lock --section center"
        fi
    else
        log "inside Hyprland, place with: omarchy bar put kidlock.keyboard-lock --section center"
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
  * Read README.md security limitations and TESTING.md before classroom use.
EOF
