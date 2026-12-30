from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from kineticsync.merge import apply_snapshot, merge_kineticwe, merge_noctalia_settings, merge_shortcuts
from kineticsync.options import BackupOptions, save_options
from kineticsync.paths import Paths
from kineticsync.snapshot import export_snapshot, snapshot_hash
from kineticsync.sync import compare, save_state
from kineticsync.toml_io import dump_toml, load_toml, write_toml


KINETICWE = """[Desktops]
Id_1=aaa
Number=4
Rows=1

[Mouse]
cursorSize=24
cursorTheme=breeze_cursors

[Plugins]
blurEnabled=false

[Tiling]
TilingCornerRadius=10

[Tiling][aaa][screen]
padding=4
tiles={}

[Windows]
FocusPolicy=FocusFollowsMouse

[Xwayland]
Scale=1.25
"""

SHORTCUTS = """[ActivityManager]
switch-to-activity-local=none,none,Switch

[applications]
kitty=Meta+Return,none,kitty
"""

SETTINGS = {
    "config_version": 20,
    "bar": {"default": {"start": ["launcher"]}},
    "plugins": {
        "enabled": ["caleb/demo"],
        "source": [
            {"kind": "git", "location": "https://example.com/plugins.git", "name": "git"},
            {"kind": "path", "location": "~/DemoPlugin", "name": "Demo"},
        ],
    },
    "shell": {"avatar_path": "", "polkit_agent": True},
    "wallpaper": {
        "default": {"path": "/usr/share/wallpaper.png"},
        "last": {"path": "/tmp/local-last.png"},
        "monitors": {"eDP-1": {"path": "/tmp/local-monitor.png"}},
    },
    "lockscreen_widgets": {
        "enabled": False,
        "schema_version": 2,
        "widget_order": ["lockscreen-login-box@eDP-1"],
        "grid": {"cell_size": 16},
        "widget": {
            "lockscreen-login-box@eDP-1": {
                "cx": 10.0,
                "cy": 20.0,
                "output": "eDP-1",
                "type": "login_box",
                "settings": {"layout": "regular"},
            }
        },
    },
    "widget": {"widget": {"type": "demo"}},
}


class SyncTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name)
        self.paths = Paths(home=self.home)
        self.paths.kinetic.mkdir(parents=True)
        (self.paths.kinetic / "keybinds.kwe").write_text("[applications]\nkitty=Meta+Return\n", encoding="utf-8")
        (self.paths.kinetic / "custom-keybinds.kwe").write_text("[applications]\nkitty=kitty\n", encoding="utf-8")
        (self.paths.kinetic / "appearance.kwe").write_text("[Appearance]\nCursorSize=24\n", encoding="utf-8")
        (self.paths.kinetic / "rules.kwe").write_text("[General]\ncount=0\n", encoding="utf-8")
        (self.paths.kinetic / "kglobalaccelrc").write_text("[Migration]\nFlag=1\n", encoding="utf-8")
        (self.paths.kinetic / "kglobalshortcutsrc").write_text(SHORTCUTS, encoding="utf-8")
        (self.paths.kinetic / "kineticwe.kwe").write_text(KINETICWE, encoding="utf-8")
        (self.paths.kinetic / "kineticweoutputconfig.json").write_text("[]\n", encoding="utf-8")
        (self.paths.kinetic / "kinetic-settings.kwe").write_text("[PointingDevices]\nMouse=event18\n", encoding="utf-8")
        self.paths.noctalia_settings.parent.mkdir(parents=True)
        write_toml(self.paths.noctalia_settings, SETTINGS)
        plugin = self.home / "DemoPlugin"
        (plugin / ".git").mkdir(parents=True)
        (plugin / ".git" / "config").write_text("secret\n", encoding="utf-8")
        (plugin / "plugin.toml").write_text("name = \"demo\"\n", encoding="utf-8")
        (plugin / "__pycache__").mkdir()
        (plugin / "__pycache__" / "x.pyc").write_bytes(b"cache")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_export_keeps_portable_files_and_skips_machine_local(self) -> None:
        dest = self.home / "snapshot"
        export_snapshot(self.paths, dest)
        kineticwe = (dest / "kineticwe" / "kineticwe.kwe").read_text(encoding="utf-8")
        self.assertIn("TilingCornerRadius=10", kineticwe)
        self.assertNotIn("Scale=1.25", kineticwe)
        self.assertNotIn("[Tiling][aaa]", kineticwe)
        self.assertNotIn("Id_1=aaa", kineticwe)
        shortcuts = (dest / "kineticwe" / "kglobalshortcutsrc").read_text(encoding="utf-8")
        self.assertNotIn("ActivityManager", shortcuts)
        self.assertTrue((dest / "plugins" / "DemoPlugin" / "plugin.toml").is_file())
        self.assertFalse((dest / "plugins" / "DemoPlugin" / ".git").exists())
        self.assertFalse((dest / "kineticwe" / "kineticweoutputconfig.json").exists())
        settings = load_toml(dest / "noctalia" / "settings.toml")
        self.assertNotIn("monitors", settings.get("wallpaper", {}))
        self.assertNotIn("widget_order", settings.get("lockscreen_widgets", {}))

    def test_merge_keeps_machine_local_kinetic_and_noctalia(self) -> None:
        dest = self.home / "snapshot"
        export_snapshot(self.paths, dest)
        (self.paths.kinetic / "kineticwe.kwe").write_text(
            KINETICWE.replace("Scale=1.25", "Scale=1.5").replace("TilingCornerRadius=10", "TilingCornerRadius=4"),
            encoding="utf-8",
        )
        local_settings = load_toml(self.paths.noctalia_settings)
        local_settings["wallpaper"]["monitors"]["eDP-1"]["path"] = "/tmp/keep-me.png"
        local_settings["lockscreen_widgets"]["widget"]["lockscreen-login-box@eDP-1"]["cx"] = 99.0
        write_toml(self.paths.noctalia_settings, local_settings)

        apply_snapshot(self.paths, dest)

        merged = (self.paths.kinetic / "kineticwe.kwe").read_text(encoding="utf-8")
        self.assertIn("Scale=1.5", merged)
        self.assertIn("TilingCornerRadius=10", merged)
        self.assertIn("[Tiling][aaa][screen]", merged)
        settings = load_toml(self.paths.noctalia_settings)
        self.assertEqual(settings["wallpaper"]["monitors"]["eDP-1"]["path"], "/tmp/keep-me.png")
        self.assertEqual(settings["lockscreen_widgets"]["widget"]["lockscreen-login-box@eDP-1"]["cx"], 99.0)
        self.assertEqual(
            (self.paths.kinetic / "kinetic-settings.kwe").read_text(encoding="utf-8"),
            "[PointingDevices]\nMouse=event18\n",
        )
        self.assertEqual((self.paths.kinetic / "kineticweoutputconfig.json").read_text(encoding="utf-8"), "[]\n")

    def test_missing_wallpaper_path_keeps_local_default(self) -> None:
        local = {
            "wallpaper": {"default": {"path": "/tmp/local-default.png"}},
        }
        remote = {
            "wallpaper": {"default": {"path": "/definitely/missing/wallpaper.png"}},
        }
        merged = merge_noctalia_settings(local, remote, self.paths)
        self.assertEqual(merged["wallpaper"]["default"]["path"], "/tmp/local-default.png")

    def test_shortcut_merge_keeps_local_activity_section(self) -> None:
        merged = merge_shortcuts(SHORTCUTS, "[applications]\nkitty=Meta+T,none,kitty\n")
        self.assertIn("switch-to-activity-local", merged)
        self.assertIn("Meta+T", merged)

    def test_kineticwe_merge_updates_only_portable_keys(self) -> None:
        remote = "[Tiling]\nTilingCornerRadius=12\n\n[Xwayland]\nScale=2\n"
        merged = merge_kineticwe(KINETICWE, remote)
        self.assertIn("TilingCornerRadius=12", merged)
        self.assertIn("Scale=1.25", merged)

    def test_plugin_restore_preserves_git_dir(self) -> None:
        dest = self.home / "snapshot"
        export_snapshot(self.paths, dest)
        plugin_file = self.home / "DemoPlugin" / "plugin.toml"
        plugin_file.write_text("name = \"changed\"\n", encoding="utf-8")
        apply_snapshot(self.paths, dest)
        self.assertEqual(plugin_file.read_text(encoding="utf-8"), "name = \"demo\"\n")
        self.assertTrue((self.home / "DemoPlugin" / ".git" / "config").is_file())

    def test_conflict_when_local_and_remote_both_changed(self) -> None:
        repo = self.paths.repo_dir
        export_snapshot(self.paths, repo)
        digest = snapshot_hash(repo)
        save_state(self.paths, "commit-a", digest)
        (self.paths.kinetic / "keybinds.kwe").write_text("[applications]\nkitty=Meta+Y\n", encoding="utf-8")
        (repo / "kineticwe" / "keybinds.kwe").write_text("[applications]\nkitty=Meta+U\n", encoding="utf-8")

        # compare() reads origin/main through git; seed a fake remote head by writing state
        # and monkeypatching remote lookup through a local commit is heavier than needed.
        from kineticsync import sync as sync_module

        original = sync_module.remote_head
        sync_module.remote_head = lambda _paths: "commit-b"
        try:
            self.assertEqual(compare(self.paths), "conflict")
        finally:
            sync_module.remote_head = original

    def test_disabled_kineticwe_is_left_out_of_the_snapshot(self) -> None:
        save_options(self.paths, BackupOptions(kineticwe=False))
        dest = self.home / "snapshot"
        export_snapshot(self.paths, dest)
        self.assertFalse((dest / "kineticwe").exists())
        self.assertTrue((dest / "noctalia" / "settings.toml").is_file())

    def test_toml_round_trip_keeps_plugin_sources(self) -> None:
        text = dump_toml(SETTINGS)
        path = self.home / "round.toml"
        path.write_text(text, encoding="utf-8")
        loaded = load_toml(path)
        self.assertEqual(loaded["plugins"]["source"][1]["location"], "~/DemoPlugin")
        self.assertEqual(loaded["lockscreen_widgets"]["widget"]["lockscreen-login-box@eDP-1"]["cx"], 10.0)


if __name__ == "__main__":
    unittest.main()
