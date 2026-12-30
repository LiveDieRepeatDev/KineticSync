from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from kineticsync.apps import discover_default_apps, find_config_paths, resolve_app
from kineticsync.merge import apply_snapshot
from kineticsync.options import BackupOptions, load_options, save_options
from kineticsync.paths import Paths
from kineticsync.snapshot import export_snapshot
from kineticsync.github import load_config, save_config, select_repo


def _write_desktop(folder: Path, desktop_id: str, name: str, command: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / desktop_id).write_text(
        "\n".join(
            [
                "[Desktop Entry]",
                f"Name={name}",
                f"Exec={command}",
                f"TryExec={command}",
                "Type=Application",
                "",
            ]
        ),
        encoding="utf-8",
    )


class DefaultAppDiscoveryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name)
        self.paths = Paths(home=self.home)
        self.paths.config_home.mkdir(parents=True)
        self.paths.kinetic.mkdir(parents=True)
        apps = self.paths.data_home / "applications"
        _write_desktop(apps, "ghostty.desktop", "Ghostty", "ghostty")
        _write_desktop(apps, "firefox.desktop", "Firefox", "firefox")
        _write_desktop(apps, "nautilus.desktop", "Files", "nautilus")
        _write_desktop(apps, "org.gnome.TextEditor.desktop", "Text Editor", "gnome-text-editor")
        (self.paths.config_home / "kdeglobals").write_text(
            "[General]\nTerminalApplication=ghostty\nTerminalService=ghostty.desktop\nBrowserApplication=firefox.desktop\n",
            encoding="utf-8",
        )
        (self.paths.kinetic / "kdeglobals").symlink_to(self.paths.kdeglobals)
        (self.paths.mimeapps).write_text(
            "\n".join(
                [
                    "[Default Applications]",
                    "inode/directory=nautilus.desktop",
                    "text/html=firefox.desktop",
                    "x-scheme-handler/http=firefox.desktop",
                    "x-scheme-handler/https=firefox.desktop",
                    "text/plain=org.gnome.TextEditor.desktop",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        (self.paths.config_home / "ghostty").mkdir()
        (self.paths.config_home / "ghostty" / "config").write_text("font-size = 12\n", encoding="utf-8")
        (self.paths.config_home / "nautilus").mkdir()
        (self.paths.config_home / "nautilus" / "preferences").write_text("show=true\n", encoding="utf-8")
        (self.paths.config_home / "firefox").mkdir()
        (self.paths.config_home / "firefox" / "profiles.ini").write_text("[Profile0]\nName=default\n", encoding="utf-8")
        (self.paths.config_home / "gnome-text-editor").mkdir()
        (self.paths.config_home / "gnome-text-editor" / "settings").write_text("wrap=true\n", encoding="utf-8")
        (self.paths.config_home / "kitty").mkdir()
        (self.paths.config_home / "kitty" / "kitty.conf").write_text("should-not-appear\n", encoding="utf-8")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_discovers_apps_from_this_users_config_files(self) -> None:
        apps = {app.id: app for app in discover_default_apps(self.paths)}
        self.assertEqual(set(apps), {"ghostty.desktop", "firefox.desktop", "nautilus.desktop", "org.gnome.TextEditor.desktop"})
        self.assertIn("Terminal emulator", apps["ghostty.desktop"].roles)
        self.assertIn("Web browser", apps["firefox.desktop"].roles)
        self.assertIn("File manager", apps["nautilus.desktop"].roles)
        self.assertIn("Text editor", apps["org.gnome.TextEditor.desktop"].roles)
        self.assertNotIn("kitty.desktop", apps)
        self.assertNotIn("kitty", apps)

    def test_config_paths_follow_the_resolved_app(self) -> None:
        ghostty = resolve_app(self.paths, "ghostty.desktop")
        found = find_config_paths(self.paths, ghostty)
        self.assertTrue(any(path.name == "ghostty" for path in found))
        self.assertFalse(any(path.name == "kitty" for path in found))

    def test_other_user_files_produce_a_different_app_list(self) -> None:
        other_temp = tempfile.TemporaryDirectory()
        try:
            other_home = Path(other_temp.name)
            other = Paths(home=other_home)
            other.config_home.mkdir(parents=True)
            other.kinetic.mkdir(parents=True)
            apps = other.data_home / "applications"
            _write_desktop(apps, "alacritty.desktop", "Alacritty", "alacritty")
            _write_desktop(apps, "thunar.desktop", "Thunar File Manager", "thunar")
            (other.kdeglobals).write_text(
                "[General]\nTerminalApplication=alacritty\nTerminalService=alacritty.desktop\n",
                encoding="utf-8",
            )
            (other.mimeapps).write_text(
                "[Default Applications]\ninode/directory=thunar.desktop\n",
                encoding="utf-8",
            )
            names = {app.name for app in discover_default_apps(other)}
            self.assertEqual(names, {"Alacritty", "Thunar File Manager"})
            self.assertNotIn("Ghostty", names)
            self.assertNotIn("Firefox", names)
        finally:
            other_temp.cleanup()

    def test_selected_app_configs_are_exported_and_restored(self) -> None:
        save_options(
            self.paths,
            BackupOptions(apps=["ghostty.desktop", "nautilus.desktop"]),
        )
        dest = self.home / "snapshot"
        manifest = export_snapshot(self.paths, dest)
        exported_ids = {item["id"] for item in manifest["apps"]}
        self.assertEqual(exported_ids, {"ghostty.desktop", "nautilus.desktop"})
        self.assertTrue((dest / "apps" / "ghostty.desktop" / "tree" / ".config" / "ghostty" / "config").is_file())
        self.assertFalse((dest / "apps" / "firefox.desktop").exists())

        (self.paths.config_home / "ghostty" / "config").write_text("font-size = 18\n", encoding="utf-8")
        apply_snapshot(self.paths, dest)
        self.assertEqual(
            (self.paths.config_home / "ghostty" / "config").read_text(encoding="utf-8"),
            "font-size = 12\n",
        )

    def test_unselected_apps_are_left_out_of_the_snapshot(self) -> None:
        dest = self.home / "snapshot"
        manifest = export_snapshot(self.paths, dest)
        self.assertEqual(manifest["apps"], [])
        self.assertFalse((dest / "apps").exists())

    def test_saving_repo_keeps_backup_choices(self) -> None:
        save_options(self.paths, BackupOptions(kineticwe=False, apps=["ghostty.desktop"]))
        save_config(self.paths, "LiveDieRepeatDev/desk-settings")
        options = load_options(self.paths)
        self.assertFalse(options.kineticwe)
        self.assertEqual(options.apps, ["ghostty.desktop"])
        self.assertEqual(load_config(self.paths)["repo"], "LiveDieRepeatDev/desk-settings")

    def test_select_repo_keeps_backup_choices(self) -> None:
        save_options(self.paths, BackupOptions(default_choices=True, apps=["firefox.desktop"]))
        select_repo(self.paths, "desk-settings")
        options = load_options(self.paths)
        self.assertTrue(options.default_choices)
        self.assertEqual(options.apps, ["firefox.desktop"])


if __name__ == "__main__":
    unittest.main()
