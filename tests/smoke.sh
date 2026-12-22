#!/usr/bin/env bash
# tests/smoke.sh -- LIVE Hyprland integration checks (safe, self-restoring).
#
# Run from a checkout (no install or ~/.config edits required):
#   ./tests/smoke.sh
#
# If the kidlock submap is not currently registered, this script registers it
# temporarily in an inactive submap and removes it with `hyprctl reload` on exit.
# It briefly toggles lock ON/OFF for roundtrip checks and ALWAYS restores an
# unlocked/default session on exit (unless you started inside kidlock itself).

set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CLI="${KIDLOCK_BIN:-${ROOT}/bin/kidlock}"
CONF="${HOME}/.config/kidlock/kidlock.conf"

PASS=0; FAIL=0; SKIP=0
ok()   { PASS=$((PASS + 1)); printf 'PASS: %s\n' "$*"; }
fail() { FAIL=$((FAIL + 1)); printf 'FAIL: %s\n' "$*"; }
skip() { SKIP=$((SKIP + 1)); printf 'SKIP: %s\n' "$*"; }

command -v hyprctl >/dev/null 2>&1 || { echo "FAIL: hyprctl not on PATH"; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo "FAIL: python3 not on PATH"; exit 1; }
[ -x "${CLI}" ] || { echo "FAIL: CLI not executable: ${CLI}"; exit 1; }

START_SUB="$(hyprctl submap 2>/dev/null | head -n1 || true)"
case "${START_SUB}" in
    default|reset|kidlock) ;;
    *) echo "FAIL: refusing to run from non-standard submap '${START_SUB}'"; exit 1 ;;
esac

kid_count() {
    hyprctl -j binds 2>/dev/null | python3 -c '
import json, sys
try:
    print(sum(1 for b in json.load(sys.stdin) if b.get("submap") == "kidlock"))
except Exception:
    print(0)
' 2>/dev/null
}

HAD_SUBMAP=0
[ "$(kid_count)" -gt 0 ] 2>/dev/null && HAD_SUBMAP=1
LOADED_TEMP=0
TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/kidlock-smoke.XXXXXX")" || exit 1

cleanup() {
    local rc=$?
    trap - EXIT INT TERM
    # Never leave a newly-introduced lock on the user's keyboard; if it was
    # already locked in kidlock before the test, restore that prior state.
    if [ "${START_SUB}" = "kidlock" ] && [ "${HAD_SUBMAP}" -eq 1 ]; then
        "${CLI}" lock --quiet >/dev/null 2>&1 || true
    else
        "${CLI}" unlock --quiet >/dev/null 2>&1 || true
    fi
    if [ "${LOADED_TEMP}" -eq 1 ]; then
        hyprctl reload >/dev/null 2>&1 || true
        for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do
            [ "$(kid_count)" -eq 0 ] && break
            sleep 0.1
        done
        if [ "$(kid_count)" -ne 0 ]; then
            printf 'FAIL: cleanup left temporary kidlock binds registered (session is unlocked)\n' >&2
            rc=1
        fi
    fi
    rm -rf "${TMP_DIR}"
    exit "${rc}"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if [ "${HAD_SUBMAP}" -eq 0 ]; then
    if python3 "${ROOT}/lib/generate_lua.py" --config "${CONF}" --output "${TMP_DIR}/kidlock.lua" >/dev/null \
        && hyprctl eval "dofile(\"${TMP_DIR}/kidlock.lua\")" >/dev/null 2>&1; then
        LOADED_TEMP=1
        ok "temporary kidlock submap registered (cleaned up on exit)"
    else
        fail "could not register temporary kidlock submap"
        exit 1
    fi
fi

# 1. Full bind/config matrix doctor -------------------------------------------
if "${CLI}" doctor; then ok "doctor: full bind matrix matches config and typing keys unbound"
else fail "doctor failed (see output above)"; fi

# 2. Lock / unlock / toggle roundtrip -----------------------------------------
if "${CLI}" lock --quiet >/dev/null 2>&1 \
    && [ "$(hyprctl submap | head -n1)" = "kidlock" ] \
    && [ "$("${CLI}" status)" = "LOCKED" ]; then
    ok "lock turns lock ON (submap=kidlock, status=LOCKED)"
else
    fail "lock roundtrip"
fi

if "${CLI}" status --waybar | python3 -c 'import json,sys; d=json.load(sys.stdin); sys.exit(0 if d.get("class")=="locked" else 1)' 2>/dev/null; then
    ok "Waybar JSON reports locked state"
else
    fail "Waybar JSON (locked)"
fi

if "${CLI}" toggle --quiet >/dev/null 2>&1 && [ "$("${CLI}" status)" = "UNLOCKED" ] \
    && [ "$(hyprctl submap | head -n1)" != "kidlock" ]; then
    ok "toggle turns lock OFF"
else
    fail "toggle OFF"
fi

if "${CLI}" toggle --quiet >/dev/null 2>&1 && [ "$("${CLI}" status)" = "LOCKED" ]; then
    ok "second toggle turns lock back ON"
else
    fail "toggle ON"
fi

if "${CLI}" status --waybar | python3 -c 'import json,sys; d=json.load(sys.stdin); sys.exit(0 if d.get("class")=="locked" else 1)' 2>/dev/null; then
    ok "Waybar JSON tracks lock again"
else
    fail "Waybar JSON after second lock"
fi

if "${CLI}" unlock --quiet >/dev/null 2>&1 && [ "$("${CLI}" status)" = "UNLOCKED" ] \
    && "${CLI}" status --waybar | python3 -c 'import json,sys; d=json.load(sys.stdin); sys.exit(0 if d.get("class")=="unlocked" else 1)' 2>/dev/null; then
    ok "unlock turns lock OFF and Waybar JSON reports unlocked"
else
    fail "unlock roundtrip"
fi

# 3. Recovery without inherited session env (simulates bare VT / SSH shell) ---
# env -i strips HYPRLAND_INSTANCE_SIGNATURE and XDG_RUNTIME_DIR; only HOME and
# PATH remain, like a minimal non-graphical login shell.
if "${CLI}" lock --quiet >/dev/null 2>&1 \
    && env -i HOME="${HOME}" PATH="/usr/bin:/bin" "${CLI}" unlock --quiet >/dev/null 2>&1 \
    && [ "$("${CLI}" status)" = "UNLOCKED" ] \
    && [ "$(hyprctl submap | head -n1)" != "kidlock" ]; then
    ok "emergency unlock works from bare environment (no HIS/XDG env, no daemon)"
else
    fail "bare-environment emergency unlock"
fi

# 4. Physical-keyboard matrix remains an explicit human step ------------------
# wtype uses virtual-keyboard protocol input, which bypasses compositor bind
# matching here; treating it as proof would be false confidence.
skip "physical-keyboard typing + shortcut matrix requires a real keyboard (TESTING.md items 1-14)"

printf '\nRESULT: %d pass, %d fail, %d skip\n' "${PASS}" "${FAIL}" "${SKIP}"
[ "${FAIL}" -eq 0 ]
