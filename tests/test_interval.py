from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from kineticsync.options import (
    format_interval,
    load_options,
    normalize_interval,
    save_interval,
    systemd_interval,
)
from kineticsync.paths import Paths
from kineticsync.reload import reload_after_restore
from kineticsync.toml_io import write_toml


class IntervalTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.paths = Paths(home=Path(self.temp.name))

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_default_interval_is_one_hour(self) -> None:
        options = load_options(self.paths)
        self.assertEqual(options.sync_days, 0)
        self.assertEqual(options.sync_hours, 1)
        self.assertEqual(options.interval_label(), "1 hour")

    def test_zero_interval_becomes_one_hour(self) -> None:
        self.assertEqual(normalize_interval(0, 0), (0, 1))
        self.assertEqual(systemd_interval(0, 0), "3600s")

    def test_days_and_hours_are_saved(self) -> None:
        days, hours = save_interval(self.paths, 2, 5)
        self.assertEqual((days, hours), (2, 5))
        options = load_options(self.paths)
        self.assertEqual(options.interval_label(), "2 days and 5 hours")
        self.assertEqual(systemd_interval(2, 5), "190800s")
        self.assertEqual(format_interval(1, 0), "1 day")

    def test_restore_skips_noctalia_reload_when_nothing_changed(self) -> None:
        self.paths.noctalia_settings.parent.mkdir(parents=True)
        write_toml(self.paths.noctalia_settings, {"shell": {"polkit_agent": True}})
        with patch("kineticsync.reload.reload_desktop") as reload_desktop:
            reload_desktop.return_value = []
            messages = reload_after_restore(self.paths, [])
        self.assertEqual(messages, [])
        reload_desktop.assert_called_once_with(noctalia=False, keybinds=False)

    def test_restore_reloads_noctalia_only_when_settings_change(self) -> None:
        self.paths.kinetic.mkdir(parents=True)
        self.paths.noctalia_settings.parent.mkdir(parents=True)
        write_toml(self.paths.noctalia_settings, {"shell": {"polkit_agent": True}})
        with patch("kineticsync.reload.reload_desktop") as reload_desktop:
            reload_desktop.return_value = ["Reloaded Noctalia settings"]
            reload_after_restore(self.paths, [str(self.paths.noctalia_settings)])
        reload_desktop.assert_called_once_with(noctalia=True, keybinds=False)

    def test_restore_reapplies_keybinds_without_reloading_noctalia(self) -> None:
        self.paths.kinetic.mkdir(parents=True)
        keybinds = self.paths.kinetic / "keybinds.kwe"
        keybinds.write_text("[applications]\n", encoding="utf-8")
        self.paths.noctalia_settings.parent.mkdir(parents=True)
        write_toml(self.paths.noctalia_settings, {"shell": {"polkit_agent": True}})
        with patch("kineticsync.reload.reload_desktop") as reload_desktop:
            reload_desktop.return_value = ["Reapplied KineticWE keybinds"]
            reload_after_restore(self.paths, [str(keybinds)])
        reload_desktop.assert_called_once_with(noctalia=False, keybinds=True)


if __name__ == "__main__":
    unittest.main()
