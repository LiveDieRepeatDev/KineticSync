from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from kineticsync.paths import Paths
from kineticsync.theme import builtin_colors, load_palette, palette_from_roles


class ThemeTests(unittest.TestCase):
    def test_catppuccin_matches_kinetic_settings_colors(self) -> None:
        colors = builtin_colors("Catppuccin", "dark")
        self.assertEqual(colors["surface"], "#1e1e2e")
        self.assertEqual(colors["primary"], "#cba6f7")
        self.assertEqual(colors["on_surface"], "#cdd6f4")
        self.assertEqual(colors["surface_container"], "#313244")
        self.assertEqual(colors["secondary"], "#fab387")

    def test_community_catalog_fills_missing_roles(self) -> None:
        colors = palette_from_roles(
            {
                "primary": "#33b1ff",
                "secondary": "#42be65",
                "tertiary": "#be95ff",
                "error": "#ee5396",
                "surface": "#161616",
                "surface_container": "#262626",
            },
            "dark",
        )
        self.assertEqual(colors["surface"], "#161616")
        self.assertEqual(colors["primary"], "#33b1ff")
        self.assertTrue(colors["on_surface"].startswith("#"))
        self.assertTrue(colors["surface_container_high"].startswith("#"))

    def test_settings_file_selects_builtin_palette(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            settings = home / ".local/state/noctalia-kwe/settings.toml"
            settings.parent.mkdir(parents=True)
            settings.write_text(
                '[theme]\nsource = "builtin"\nbuiltin = "Nord"\nmode = "dark"\n',
                encoding="utf-8",
            )
            palette = load_palette(Paths(home), use_ipc=False)
            self.assertEqual(palette.name, "Nord")
            self.assertEqual(palette.colors["surface"], "#2e3440")
            self.assertEqual(palette.colors["primary"], "#8fbcbb")

    def test_custom_palette_file_is_read(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            settings = home / ".local/state/noctalia-kwe/settings.toml"
            settings.parent.mkdir(parents=True)
            settings.write_text(
                '[theme]\nsource = "custom"\ncustom_palette = "Mine"\nmode = "dark"\n',
                encoding="utf-8",
            )
            palette_file = home / ".config/noctalia/palettes/Mine.json"
            palette_file.parent.mkdir(parents=True)
            palette_file.write_text(
                json.dumps(
                    {
                        "version": 2,
                        "dark": {
                            "primary": "#a6e22e",
                            "on_primary": "#272822",
                            "surface": "#272822",
                            "on_surface": "#f8f8f2",
                            "surface_container": "#3e3d32",
                            "on_surface_variant": "#a6e22e",
                            "outline_variant": "#75715e",
                        },
                    }
                ),
                encoding="utf-8",
            )
            palette = load_palette(Paths(home), use_ipc=False)
            self.assertEqual(palette.source, "custom")
            self.assertEqual(palette.colors["primary"], "#a6e22e")
            self.assertEqual(palette.colors["surface"], "#272822")


if __name__ == "__main__":
    unittest.main()
