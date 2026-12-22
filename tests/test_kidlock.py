#!/usr/bin/env python3
"""Offline tests for kidlock (stdlib only, never touches the real session).

Uses temporary HOME/XDG_RUNTIME_DIR directories, real temporary Unix socket
files for discovery checks, and fake hyprctl/systemctl/omarchy executables.

Run: python3 tests/test_kidlock.py
"""

import importlib.util
import itertools
import json
import os
from pathlib import Path
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "bin" / "kidlock"
GEN_PATH = ROOT / "lib" / "generate_lua.py"
PLUGIN_ID = "io.github.jaku8sko.kidlock"
LEGACY_PLUGIN_ID = "kidlock.keyboard-lock"

spec = importlib.util.spec_from_file_location("kidlock_gen", GEN_PATH)
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)


def spec_to_pair(spec_string):
    parts = spec_string.split(" + ")
    key = parts[-1]
    bits = {"SHIFT": 1, "CTRL": 4, "ALT": 8, "SUPER": 64}
    sid = {
        "Shift_L": 1, "Control_L": 4, "Control_R": 4,
        "Alt_L": 8, "Alt_R": 8, "Super_L": 64, "Super_R": 64,
    }
    mask = 0
    for item in parts[:-1]:
        mask |= bits[item]
    mask |= sid.get(key, 0)
    return mask, key


FAKE_HYPRCTL = r'''#!/usr/bin/env python3
import json, os, pathlib, sys

d = pathlib.Path(os.environ["FAKE_HYPR_DIR"])
args = sys.argv[1:]
with (d / "calls.log").open("a", encoding="utf-8") as fh:
    fh.write(json.dumps(args) + "\n")

def fail_tick():
    f = d / "fail-count"
    if f.exists():
        n = int(f.read_text() or "0")
        if n > 0:
            f.write_text(str(n - 1))
            sys.exit(1)

cmd = args[0] if args else ""
if cmd in ("submap", "eval", "binds") or args[:2] == ["-j", "binds"]:
    if os.environ.get("FAKE_HYPR_DOWN") == "1":
        sys.exit(1)
    fail_tick()

if cmd == "submap":
    print((d / "submap").read_text().strip())
elif cmd in ("binds",) or args[:2] == ["-j", "binds"]:
    sys.stdout.write((d / "binds.json").read_text())
elif cmd == "eval":
    code = " ".join(args[1:])
    if os.environ.get("FAKE_DISPATCH_FAIL") == "1":
        print("error: simulated dispatch error", file=sys.stderr)
        sys.exit(7)
    if os.environ.get("FAKE_DISPATCH_SILENT_FAIL") != "1":
        if 'submap("kidlock")' in code:
            (d / "submap").write_text("kidlock\n")
        elif 'submap("reset")' in code:
            (d / "submap").write_text("default\n")
    print("ok")
elif cmd == "reload":
    with (d / "reload-count").open("a") as fh:
        fh.write("1\n")
    (d / "configerrors").write_text("")
    print("ok")
elif cmd == "configerrors":
    sys.stdout.write((d / "configerrors").read_text())
elif cmd == "version":
    print("Hyprland 0.57.2 (fake for tests)")
sys.exit(0)
'''

FAKE_LOGGER = r'''#!/usr/bin/env python3
import json, os, pathlib, sys
d = pathlib.Path(os.environ["FAKE_HYPR_DIR"])
name = pathlib.Path(sys.argv[0]).name
with (d / (name + ".jsonl")).open("a", encoding="utf-8") as fh:
    fh.write(json.dumps(sys.argv[1:]) + "\n")
if name == "omarchy-shell":
    mode = os.environ.get("FAKE_SHELL_IPC", "1")
    if mode == "0":
        sys.exit(1)
    if sys.argv[1:3] == ["shell", "setPluginEnabled"]:
        print("unknown" if mode == "unknown" else "ok")
sys.exit(0)
'''


class BaseCase(unittest.TestCase):
    def setUp(self):
        self.tmp_obj = tempfile.TemporaryDirectory(prefix="kidlock-unit-")
        self.tmp = Path(self.tmp_obj.name)
        self.home = self.tmp / "home"
        self.xdg = self.tmp / "runtime"
        self.fake_bin = self.tmp / "bin"
        self.fake_state = self.tmp / "fake-hypr"
        for p in (self.home, self.xdg, self.fake_bin, self.fake_state):
            p.mkdir(parents=True, exist_ok=True)
        (self.home / ".config" / "kidlock").mkdir(parents=True)
        self._sockets = []
        self.sig = "fakesig_100_1"
        self._make_instance_socket(self.sig)

        self._write_exe(self.fake_bin / "hyprctl", FAKE_HYPRCTL)
        for name in ("systemctl", "omarchy", "omarchy-shell", "notify-send", "omarchy-notification-send"):
            self._write_exe(self.fake_bin / name, FAKE_LOGGER)

        (self.fake_state / "submap").write_text("default\n")
        (self.fake_state / "binds.json").write_text("[]\n")
        (self.fake_state / "configerrors").write_text("")

        self.base_env = {
            "HOME": str(self.home),
            "XDG_RUNTIME_DIR": str(self.xdg),
            "HYPRLAND_INSTANCE_SIGNATURE": self.sig,
            "PATH": f"{self.fake_bin}:/usr/bin:/bin",
            "FAKE_HYPR_DIR": str(self.fake_state),
            "LANG": "C.UTF-8",
        }


    def tearDown(self):
        for s in getattr(self, "_sockets", []):
            s.close()
        self.tmp_obj.cleanup()

    @staticmethod
    def _write_exe(path, content):
        path.write_text(content, encoding="utf-8")
        path.chmod(0o755)

    def _make_instance_socket(self, sig):
        sock_dir = self.xdg / "hypr" / sig
        sock_dir.mkdir(parents=True, exist_ok=True)
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.bind(str(sock_dir / ".socket.sock"))
        self._sockets.append(s)
        return s

    def env(self, extra=None):
        e = dict(self.base_env)
        for k, v in (extra or {}).items():
            if v is None:
                e.pop(k, None)
            else:
                e[k] = v
        return e

    def run_cli(self, *args, extra_env=None):
        return subprocess.run(
            [str(CLI), *args], env=self.env(extra_env),
            capture_output=True, text=True, timeout=25,
        )

    def write_conf(self, text):
        p = self.home / ".config" / "kidlock" / "kidlock.conf"
        p.write_text(text, encoding="utf-8")
        return p

    def write_binds_fixture(self, conf_overrides=None, mutate=None):
        conf = dict(gen.DEFAULTS)
        conf.update(conf_overrides or {})
        tables = gen.build_tables(conf)
        binds = []
        for s in gen.all_specs(tables):
            mask, key = spec_to_pair(s)
            binds.append({
                "submap": "kidlock",
                "modmask": mask,
                "key": key,
                "non_consuming": False,
                "release": False,
                "mouse": False,
                "submap_universal": "false",
                "dispatcher": "HL.Dispatcher(no_op)",
                "description": "kidlock: swallow " + s,
            })
        if mutate:
            binds = mutate(binds)
        (self.fake_state / "binds.json").write_text(json.dumps(binds))
        return binds


class GeneratorTests(unittest.TestCase):
    def test_default_sticky_and_unique_specs(self):
        tables = gen.build_tables(gen.DEFAULTS)
        specs = gen.all_specs(tables)
        self.assertEqual(len(specs), 1282)
        self.assertEqual(len(specs), len(set(specs)))
        text = gen.generate(gen.DEFAULTS)
        self.assertIn('hl.define_submap("kidlock", function()', text)
        self.assertNotIn('hl.define_submap("kidlock", "reset"', text)
        self.assertIn("handle ~= nil", text)

    def test_all_non_pure_shift_shortcut_modifiers_covered(self):
        mod_bits = {"CTRL": 4, "ALT": 8, "SUPER": 64, "SHIFT": 1}
        masks = set()
        for group in gen.MOD_GROUPS:
            mask = 0
            for part in group.split(" + "):
                mask |= mod_bits[part]
            masks.add(mask)
        expected = {
            s | c | a | w
            for s, c, a, w in itertools.product((0, 1), (0, 4), (0, 8), (0, 64))
            if (c or a or w)
        }
        self.assertEqual(masks, expected)
        self.assertEqual(len(masks), 14)
        self.assertNotIn(0, masks)
        self.assertNotIn(1, masks)

    def test_typing_and_altgr_not_bare_bound(self):
        tables = gen.build_tables(gen.DEFAULTS)
        bare = set(tables["BARE"])
        for k in gen.LETTERS + gen.DIGITS + gen.PUNCT + ["SPACE", "Return", "BackSpace", "Delete"]:
            self.assertNotIn(k, bare)
            self.assertNotIn(f"SHIFT + {k}", bare)
        for forbidden in ("Shift_L", "Shift_R", "ISO_Level3_Shift"):
            self.assertNotIn(forbidden, bare)
            self.assertNotIn(forbidden, tables["MODKEYS"])
        for needed in ("SHIFT + Escape", "SHIFT + F10", "XF86Back", "Control_L", "Alt_L"):
            found = needed in bare or needed in tables["MODKEYS"]
            self.assertTrue(found, needed)

    def test_flags_gate_bare_and_sys_modkeys_only(self):
        conf = {"BLOCK_TAB": "false", "BLOCK_FKEYS": "no", "BLOCK_SYS": "off"}
        tables = gen.build_tables(conf)
        self.assertNotIn("Tab", tables["BARE"])
        self.assertNotIn("SHIFT + Tab", tables["BARE"])
        self.assertFalse(any("F1" in s for s in tables["BARE"]))
        self.assertIn("Tab", tables["MOD_KEYS"])  # Ctrl+Tab still blocked
        self.assertIn("F1", tables["MOD_KEYS"])
        self.assertNotIn("Super_L", tables["MODKEYS"])
        self.assertIn("Control_L", tables["MODKEYS"])
        self.assertEqual(gen.expected_bind_count(conf), len(gen.all_specs(tables)))

    def test_invalid_boolean_rejected_cleanly(self):
        with self.assertRaises(ValueError):
            gen.generate({"BLOCK_ESC": "flase"})
        p = subprocess.run(
            [sys.executable, str(GEN_PATH), "--stdout", "--config", "/dev/null"],
            capture_output=True, text=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )
        self.assertEqual(p.returncode, 0)
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "bad.conf"
            bad.write_text('BLOCK_ESC="flase"\n')
            out = Path(td) / "out.lua"
            p = subprocess.run(
                [sys.executable, str(GEN_PATH), "--config", str(bad), "--output", str(out)],
                capture_output=True, text=True,
            )
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("BLOCK_ESC", p.stderr)
            self.assertNotIn("Traceback", p.stderr)
            self.assertFalse(out.exists())

    def test_stdout_is_pure_lua_and_parent_created(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "nested" / "dir" / "kidlock.lua"
            p = subprocess.run(
                [sys.executable, str(GEN_PATH), "--stdout"],
                capture_output=True, text=True,
            )
            self.assertEqual(p.returncode, 0)
            self.assertTrue(p.stdout.startswith("-- GENERATED"))
            self.assertNotIn("kidlock: 1282 swallow binds ->", p.stdout)
            self.assertIn("1282 swallow binds", p.stderr)
            p2 = subprocess.run(
                [sys.executable, str(GEN_PATH), "--output", str(out)],
                capture_output=True, text=True,
            )
            self.assertEqual(p2.returncode, 0, p2.stderr)
            self.assertEqual(out.read_text(), p.stdout)
            self.assertFalse(list(out.parent.glob(".kidlock.lua.*")))

    def test_matching_quote_parsing(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "c"
            p.write_text("  # c\nBLOCK_ESC = 'false' \nBLOCK_TAB=\"yes\"\nBAD LINE\n")
            conf = gen.load_conf(str(p))
            self.assertEqual(conf["BLOCK_ESC"], "false")
            self.assertEqual(conf["BLOCK_TAB"], "yes")


class CliTests(BaseCase):
    def test_roundtrip_status_and_waybar_json(self):
        self.write_binds_fixture()
        r = self.run_cli("lock")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.run_cli("status").stdout.strip(), "LOCKED")
        self.assertEqual(json.loads(self.run_cli("status", "--waybar").stdout)["class"], "locked")

        self.assertEqual(self.run_cli("toggle").returncode, 0)
        self.assertEqual(self.run_cli("status", "--flat").stdout.strip(), "UNLOCKED")
        self.assertEqual(self.run_cli("toggle").returncode, 0)
        self.assertEqual(self.run_cli("status").stdout.strip(), "LOCKED")
        self.assertEqual(self.run_cli("unlock").returncode, 0)
        self.assertEqual(self.run_cli("status").stdout.strip(), "UNLOCKED")
        self.assertEqual(json.loads(self.run_cli("status", "--waybar").stdout)["class"], "unlocked")
        # No legacy state file needed or created.
        self.assertFalse((self.xdg / "kidlock" / "state").exists())

    def test_status_unreachable_is_unknown_nonzero_and_waybar_json(self):
        extra = {"FAKE_HYPR_DOWN": "1"}
        r = self.run_cli("status", extra_env=extra)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(r.stdout.strip(), "UNKNOWN")
        r2 = self.run_cli("status", "--waybar", extra_env=extra)
        self.assertEqual(r2.returncode, 0)
        self.assertEqual(json.loads(r2.stdout)["class"], "unavailable")

    def test_lock_and_unlock_verify_compositor_truth(self):
        self.write_binds_fixture()
        (self.fake_state / "submap").write_text("kidlock\n")
        # Silent dispatch failure: hyprctl exits 0, but submap stays kidlock.
        r = self.run_cli("unlock", extra_env={"FAKE_DISPATCH_SILENT_FAIL": "1"})
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual((self.fake_state / "submap").read_text().strip(), "kidlock")
        self.assertIn("still in submap 'kidlock'", r.stderr)

        (self.fake_state / "submap").write_text("default\n")
        r2 = self.run_cli("lock", extra_env={"FAKE_DISPATCH_SILENT_FAIL": "1"})
        self.assertNotEqual(r2.returncode, 0)
        self.assertEqual((self.fake_state / "submap").read_text().strip(), "default")

        r3 = self.run_cli("unlock", extra_env={"FAKE_DISPATCH_FAIL": "1"})
        self.assertNotEqual(r3.returncode, 0)

    def test_lock_refuses_missing_or_partial_submap_binds(self):
        (self.fake_state / "binds.json").write_text("[]")
        r = self.run_cli("lock")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("lock precheck failed", r.stderr)

        # Even 1,000+ binds is not enough to lock: refuse partial protection.
        self.write_binds_fixture(mutate=lambda binds: binds[:-10])
        r2 = self.run_cli("lock")
        self.assertNotEqual(r2.returncode, 0)
        self.assertEqual((self.fake_state / "submap").read_text().strip(), "default")

    def test_unlock_discovers_socket_without_session_env_and_stale_his(self):
        (self.fake_state / "submap").write_text("kidlock\n")
        r = self.run_cli("unlock", extra_env={"HYPRLAND_INSTANCE_SIGNATURE": None})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.fake_state / "submap").read_text().strip(), "default")

        (self.fake_state / "submap").write_text("kidlock\n")
        r3 = self.run_cli(
            "unlock", extra_env={"HYPRLAND_INSTANCE_SIGNATURE": "stale-signature"}
        )
        self.assertEqual(r3.returncode, 0, r3.stderr)
        self.assertEqual((self.fake_state / "submap").read_text().strip(), "default")

    def test_explicit_xdg_runtime_dir_is_respected_for_session_scope(self):
        isolated_xdg = self.tmp / "other-session-runtime"
        isolated_xdg.mkdir()
        (self.fake_state / "submap").write_text("kidlock\n")
        r = self.run_cli(
            "unlock",
            extra_env={"XDG_RUNTIME_DIR": str(isolated_xdg), "HYPRLAND_INSTANCE_SIGNATURE": None},
        )
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual((self.fake_state / "submap").read_text().strip(), "kidlock")

    def test_status_rejects_unknown_mode_and_matching_owner_can_lock(self):
        self.write_binds_fixture()
        self.assertEqual(self.run_cli("status", "--bogus").returncode, 2)
        me = subprocess.check_output(["id", "-un"], text=True).strip()
        self.write_conf(f'KIDLOCK_USER="{me}"\n')
        r = self.run_cli("lock")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_apply_config_failure_preserves_previous_output(self):
        hypr_dir = self.home / ".config" / "hypr"
        hypr_dir.mkdir(parents=True)
        out = hypr_dir / "kidlock.lua"
        out.write_text("-- previous good lua\n")
        self.write_conf('BLOCK_NAV="flase"\n')
        r = self.run_cli("apply-config")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(out.read_text(), "-- previous good lua\n")
        self.assertFalse(list(hypr_dir.glob(".kidlock.lua.*")))

    def test_ambiguous_instances_refused_unless_explicit(self):
        self._make_instance_socket("fakesig_200_2")
        (self.fake_state / "submap").write_text("kidlock\n")
        r = self.run_cli("unlock", extra_env={"HYPRLAND_INSTANCE_SIGNATURE": None})
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual((self.fake_state / "submap").read_text().strip(), "kidlock")
        # Explicit valid HIS selects one deterministically.
        r2 = self.run_cli("unlock", extra_env={"HYPRLAND_INSTANCE_SIGNATURE": self.sig})
        self.assertEqual(r2.returncode, 0, r2.stderr)

    def test_owner_uses_real_username_not_spoofed_USER_and_refuses_root(self):
        self.write_binds_fixture()
        self.write_conf('KIDLOCK_USER="not-the-real-user"\n')
        r = self.run_cli("lock", extra_env={"USER": "not-the-real-user"})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("owned by user 'not-the-real-user'", r.stderr)

        self._write_exe(
            self.fake_bin / "id",
            '#!/bin/sh\nif [ "$1" = "-u" ]; then echo 0; exit 0; fi\nexec /usr/bin/id "$@"\n',
        )
        r2 = self.run_cli("unlock", extra_env={"KIDLOCK_USER": ""})
        self.assertNotEqual(r2.returncode, 0)
        self.assertIn("refusing to run as root", r2.stderr)

    def test_doctor_exact_matrix_typing_and_config_staleness(self):
        self.write_binds_fixture()
        r = self.run_cli("doctor")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

        def drop_one(binds):
            return [b for b in binds if not (b["modmask"] == 4 and b["key"] == "W")]

        self.write_binds_fixture(mutate=drop_one)
        self.assertNotEqual(self.run_cli("doctor").returncode, 0)

        def add_bare_a(binds):
            binds.append({
                "submap": "kidlock", "modmask": 0, "key": "A",
                "non_consuming": False, "dispatcher": "HL.Dispatcher(no_op)",
            })
            return binds

        self.write_binds_fixture(mutate=add_bare_a)
        r_bad = self.run_cli("doctor")
        self.assertNotEqual(r_bad.returncode, 0)
        self.assertIn("typing key bound", r_bad.stdout)

        # Admin edits config but forgets to regenerate/reload -> doctor flags it.
        self.write_binds_fixture()
        self.write_conf('BLOCK_FKEYS="false"\n')
        r_stale = self.run_cli("doctor")
        self.assertNotEqual(r_stale.returncode, 0)
        self.assertIn("stale or partial registration", r_stale.stdout)

        # Config errors mentioning kidlock fail doctor.
        self.write_conf('BLOCK_FKEYS="true"\n')
        self.write_binds_fixture()
        (self.fake_state / "configerrors").write_text("kidlock.lua: Unknown key\n")
        self.assertNotEqual(self.run_cli("doctor").returncode, 0)

    def test_boot_lock_retry_disabled_and_invalid_config(self):
        self.write_binds_fixture()
        self.write_conf('KIDLOCK_INITIAL_STATE="LOCKED"\nKIDLOCK_ENABLED="true"\n')
        (self.fake_state / "fail-count").write_text("2")
        r = self.run_cli("boot")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.fake_state / "submap").read_text().strip(), "kidlock")

        self.write_conf('KIDLOCK_ENABLED="false"\nKIDLOCK_INITIAL_STATE="LOCKED"\n')
        r2 = self.run_cli("boot")
        self.assertEqual(r2.returncode, 0, r2.stderr)
        self.assertEqual((self.fake_state / "submap").read_text().strip(), "default")

        self.write_conf('KIDLOCK_INITIAL_STATE="LOCKD"\n')
        r3 = self.run_cli("boot")
        self.assertNotEqual(r3.returncode, 0)

    def test_boot_matches_simple_conf_parser_with_quotes_and_yes(self):
        self.write_binds_fixture()
        self.write_conf("  KIDLOCK_ENABLED = yes  \nKIDLOCK_INITIAL_STATE = 'LOCKED'\n# comment\n")
        r = self.run_cli("boot")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.fake_state / "submap").read_text().strip(), "kidlock")


class InstallUninstallSystemdTests(BaseCase):
    def outside_session_env(self):
        empty_xdg = self.tmp / "empty-xdg"
        empty_xdg.mkdir(exist_ok=True)
        return {
            "HYPRLAND_INSTANCE_SIGNATURE": None,
            "XDG_RUNTIME_DIR": str(empty_xdg),
        }

    def run_script(self, script, extra_env=None):
        return subprocess.run(
            [str(ROOT / script)], cwd=str(ROOT), env=self.env(extra_env or self.outside_session_env()),
            capture_output=True, text=True, timeout=30,
        )

    def test_apply_config_finds_sibling_without_local_bin_on_path(self):
        r = self.run_script("install.sh", self.outside_session_env())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        env_no_local = {**self.outside_session_env(), "PATH": "/usr/bin:/bin"}
        p = subprocess.run(
            [str(self.home / ".local" / "bin" / "kidlock"), "apply-config"],
            env=self.env(env_no_local), capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        lua = (self.home / ".config" / "hypr" / "kidlock.lua").read_text()
        self.assertIn('hl.define_submap("kidlock", function()', lua)

    def test_install_idempotent_and_uninstall_clean_offline_layout(self):
        hypr_dir = self.home / ".config" / "hypr"
        hypr_dir.mkdir(parents=True)
        bindings = hypr_dir / "bindings.lua"
        bindings.write_text(
            '-- require("hypr.kidlock") in a comment\n'
            'local other = require("other.hypr.kidlock")\n'
            'require("hypr.other")\n',
            encoding="utf-8",
        )
        r1 = self.run_script("install.sh")
        self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
        conf_path = self.home / ".config" / "kidlock" / "kidlock.conf"
        conf_path.write_text(conf_path.read_text() + "\n# user marker\n")

        # Add a shell.json layout so uninstall's no-IPC fallback is exercised.
        shell_json = self.home / ".config" / "omarchy" / "shell.json"
        shell_json.parent.mkdir(parents=True, exist_ok=True)
        shell_json.write_text(json.dumps({
            "bar": {
                "layout": {
                    "center": [{"id": PLUGIN_ID}, {"id": LEGACY_PLUGIN_ID}, {"id": "omarchy.clock"}],
                    "right": [{"id": PLUGIN_ID}],
                }
            },
            "plugins": [{"id": PLUGIN_ID}, {"id": LEGACY_PLUGIN_ID}, {"id": "keep.me"}],
        }))
        os.chmod(shell_json, 0o644)

        r2 = self.run_script("install.sh")
        self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
        text = bindings.read_text()
        self.assertEqual(text.count('require("hypr.kidlock")  -- kidlock'), 1)
        self.assertIn('# user marker', conf_path.read_text())
        self.assertIn('-- require("hypr.kidlock") in a comment', text)

        (self.xdg / "kidlock").mkdir(parents=True, exist_ok=True)
        (self.xdg / "kidlock" / "state").write_text("LOCKED\n")

        r3 = self.run_script("uninstall.sh", {
            "XDG_RUNTIME_DIR": str(self.xdg),
            "HYPRLAND_INSTANCE_SIGNATURE": None,
            "FAKE_SHELL_IPC": "0",
        })
        self.assertEqual(r3.returncode, 0, r3.stdout + r3.stderr)
        after = bindings.read_text()
        self.assertNotIn('require("hypr.kidlock")  -- kidlock', after)
        self.assertIn('-- require("hypr.kidlock") in a comment', after)
        self.assertIn('local other = require("other.hypr.kidlock")', after)
        self.assertIn('require("hypr.other")', after)

        cleaned = json.loads(shell_json.read_text())
        self.assertEqual(cleaned["bar"]["layout"]["center"], [{"id": "omarchy.clock"}])
        self.assertEqual(cleaned["bar"]["layout"]["right"], [])
        self.assertEqual(cleaned["plugins"], [{"id": "keep.me"}])
        self.assertEqual(stat.S_IMODE(shell_json.stat().st_mode), 0o644)

        self.assertFalse((self.home / ".local" / "bin" / "kidlock").exists())
        self.assertFalse((self.home / ".local" / "bin" / "kidlock-generate-lua").exists())
        self.assertFalse((self.home / ".config" / "systemd" / "user" / "kidlock.service").exists())
        self.assertFalse((self.home / ".config" / "omarchy" / "plugins" / PLUGIN_ID).exists())
        self.assertFalse((self.home / ".config" / "omarchy" / "plugins" / LEGACY_PLUGIN_ID).exists())
        self.assertTrue(conf_path.exists(), "admin config kept on uninstall")
        self.assertFalse((self.xdg / "kidlock").exists())

        calls = [
            json.loads(line)
            for line in (self.fake_state / "systemctl.jsonl").read_text().splitlines()
        ]
        self.assertIn(["--user", "disable", "--now", "kidlock.service"], calls)
        self.assertIn(["--user", "daemon-reload"], calls)

    def test_uninstall_uses_shell_ipc_when_available(self):
        r = self.run_script("install.sh")
        self.assertEqual(r.returncode, 0, r.stderr)
        shell_json = self.home / ".config" / "omarchy" / "shell.json"
        shell_json.parent.mkdir(parents=True, exist_ok=True)
        original = json.dumps({"bar": {"layout": {"center": [{"id": PLUGIN_ID}]}}}) + "\n"
        shell_json.write_text(original)

        r2 = self.run_script("uninstall.sh", {**self.outside_session_env(), "FAKE_SHELL_IPC": "1"})
        self.assertEqual(r2.returncode, 0, r2.stderr)
        calls = [
            json.loads(line)
            for line in (self.fake_state / "omarchy-shell.jsonl").read_text().splitlines()
        ]
        self.assertIn(["shell", "setPluginEnabled", PLUGIN_ID, "false"], calls)
        self.assertIn(["shell", "setPluginEnabled", LEGACY_PLUGIN_ID, "false"], calls)
        self.assertIn(["shell", "rescanPlugins"], calls)
        # Live shell handles persistence; uninstaller must not race-edit file.
        self.assertEqual(shell_json.read_text(), original)

        # If the shell answers but cannot handle it (not literally "ok"),
        # uninstall falls back to safe file cleanup rather than leaving stale UI.
        r3 = self.run_script("uninstall.sh", {**self.outside_session_env(), "FAKE_SHELL_IPC": "unknown"})
        self.assertEqual(r3.returncode, 0, r3.stderr)
        self.assertEqual(json.loads(shell_json.read_text())["bar"]["layout"]["center"], [])

    def test_installed_layout_doctor_and_lock_use_extensionless_generator(self):
        # Production layout: generator is named `kidlock-generate-lua` (no .py).
        # Repo-mode tests only exercised generate_lua.py and missed that
        # spec_from_file_location returns None for extensionless paths.
        r = self.run_script("install.sh")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.write_binds_fixture()
        cli = self.home / ".local" / "bin" / "kidlock"
        env = self.env()

        doc = subprocess.run([str(cli), "doctor"], env=env, capture_output=True, text=True, timeout=20)
        self.assertEqual(doc.returncode, 0, doc.stdout + doc.stderr)
        self.assertNotIn("Traceback", doc.stdout + doc.stderr)

        lock = subprocess.run([str(cli), "lock", "--quiet"], env=env, capture_output=True, text=True, timeout=20)
        self.assertEqual(lock.returncode, 0, lock.stdout + lock.stderr)
        self.assertEqual((self.fake_state / "submap").read_text().strip(), "kidlock")

        unlock = subprocess.run([str(cli), "unlock", "--quiet"], env=env, capture_output=True, text=True, timeout=20)
        self.assertEqual(unlock.returncode, 0, unlock.stdout + unlock.stderr)
        self.assertEqual((self.fake_state / "submap").read_text().strip(), "default")

    def test_systemd_unit_directives_and_verify(self):
        unit_text = (ROOT / "systemd" / "kidlock.service").read_text()
        self.assertIn("ExecStart=%h/.local/bin/kidlock boot", unit_text)
        self.assertIn("ExecStop=-%h/.local/bin/kidlock unlock --quiet", unit_text)
        self.assertNotIn("SuccessExitStatus=0 1", unit_text)
        self.assertIn("WantedBy=graphical-session.target", unit_text)

        exe = self.home / ".local" / "bin" / "kidlock"
        exe.parent.mkdir(parents=True)
        shutil.copy2(CLI, exe)
        unit_dir = self.home / ".config" / "systemd" / "user"
        unit_dir.mkdir(parents=True)
        unit_path = unit_dir / "kidlock.service"
        unit_path.write_text(unit_text.replace("%h", str(self.home)))
        p = subprocess.run(
            ["systemd-analyze", "verify", str(unit_path)],
            capture_output=True, text=True, timeout=20,
        )
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_install_inside_plugin_checkout_migrates_legacy_and_self_uninstalls(self):
        # Simulates `omarchy plugin add`: full repo checkout lives at PLUGIN_DIR
        # and user runs its install.sh from there (SRC == PLUGIN_DIR).
        plugin_dir = self.home / ".config" / "omarchy" / "plugins" / PLUGIN_ID
        plugin_dir.mkdir(parents=True)
        for name in ("manifest.json", "BarWidget.qml", "install.sh", "uninstall.sh"):
            shutil.copy2(ROOT / name, plugin_dir / name)
        for d in ("i18n", "bin", "lib", "config", "systemd"):
            shutil.copytree(ROOT / d, plugin_dir / d, dirs_exist_ok=True)

        legacy_dir = self.home / ".config" / "omarchy" / "plugins" / LEGACY_PLUGIN_ID
        legacy_dir.mkdir(parents=True)
        (legacy_dir / "manifest.json").write_text('{"id": "kidlock.keyboard-lock"}')
        shell_json = self.home / ".config" / "omarchy" / "shell.json"
        shell_json.write_text(json.dumps({
            "bar": {"layout": {"center": [{"id": LEGACY_PLUGIN_ID}, {"id": "omarchy.clock"}]}},
            "plugins": [],
        }))

        # Shell offline (FAKE_SHELL_IPC=0) -> offline legacy layout cleanup.
        r = subprocess.run(
            ["bash", str(plugin_dir / "install.sh")],
            env=self.env({**self.outside_session_env(), "FAKE_SHELL_IPC": "0"}),
            cwd=str(self.tmp), capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(legacy_dir.exists())
        layout = json.loads(shell_json.read_text())["bar"]["layout"]["center"]
        self.assertEqual(layout, [{"id": "omarchy.clock"}])
        self.assertTrue((plugin_dir / "BarWidget.qml").is_file())
        self.assertTrue((plugin_dir / "manifest.json").is_file())
        self.assertTrue((self.home / ".local" / "bin" / "kidlock").is_file())

        # Run uninstall from inside the plugin directory itself: it must remove
        # that directory without failing on reading its own script files.
        r2 = subprocess.run(
            [str(plugin_dir / "uninstall.sh")],
            env=self.env({**self.outside_session_env(), "FAKE_SHELL_IPC": "0"}),
            cwd=str(self.tmp), capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
        self.assertFalse(plugin_dir.exists())
        self.assertFalse((self.home / ".local" / "bin" / "kidlock").exists())


class MarketplaceLayoutTests(unittest.TestCase):
    def test_root_plugin_layout_id_preview_and_no_symlinks(self):
        manifests = [p for p in ROOT.rglob("manifest.json") if ".git" not in p.parts]
        self.assertEqual(manifests, [ROOT / "manifest.json"])
        manifest = json.loads((ROOT / "manifest.json").read_text())
        self.assertEqual(manifest["schemaVersion"], 1)
        self.assertEqual(manifest["id"], PLUGIN_ID)
        self.assertRegex(manifest["id"], r"^[a-z0-9][a-z0-9._-]*$")
        self.assertFalse(manifest["id"].startswith("omarchy."))
        self.assertFalse(".." in manifest["id"])
        for field in ("name", "author", "description", "version"):
            self.assertIsInstance(manifest.get(field), str)
            self.assertTrue(manifest[field].strip())
        self.assertLessEqual(len(manifest["description"]), 500)
        self.assertEqual(manifest["license"], "MIT")
        self.assertEqual(manifest["kinds"], ["bar-widget"])
        ep = manifest["entryPoints"]["barWidget"]
        self.assertEqual(ep, "BarWidget.qml")
        self.assertTrue((ROOT / ep).is_file())
        self.assertTrue((ROOT / "i18n" / "en.json").is_file())
        qml = (ROOT / "BarWidget.qml").read_text()
        self.assertIn(f'moduleName: "{PLUGIN_ID}"', qml)

        self.assertTrue((ROOT / "README.md").is_file())
        self.assertTrue((ROOT / "LICENSE").is_file())
        self.assertIn("MIT License", (ROOT / "LICENSE").read_text())
        preview = ROOT / "preview.png"
        self.assertTrue(preview.is_file() and preview.stat().st_size > 1000)
        readme = (ROOT / "README.md").read_text().lower()
        self.assertIn("install", readme)
        self.assertIn("uninstall", readme)
        self.assertIn("dependencies", readme)

        symlinks = [
            str(p) for p in ROOT.rglob("*")
            if ".git" not in p.parts and p.is_symlink()
        ]
        self.assertEqual(symlinks, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
