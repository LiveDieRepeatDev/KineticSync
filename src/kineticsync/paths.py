"""Filesystem locations used by KineticSync."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Paths:
    home: Path

    @classmethod
    def default(cls) -> Paths:
        override = os.environ.get("KINETICSYNC_HOME")
        home = Path(override).expanduser() if override else Path.home()
        return cls(home=home)

    @property
    def config_home(self) -> Path:
        return self.home / ".config"

    @property
    def data_home(self) -> Path:
        return self.home / ".local" / "share"

    @property
    def state_home(self) -> Path:
        return self.home / ".local" / "state"

    @property
    def kinetic(self) -> Path:
        return self.config_home / "kineticwe"

    @property
    def kdeglobals(self) -> Path:
        return self.config_home / "kdeglobals"

    @property
    def mimeapps(self) -> Path:
        return self.config_home / "mimeapps.list"

    @property
    def noctalia_settings(self) -> Path:
        return self.state_home / "noctalia-kwe" / "settings.toml"

    @property
    def config_dir(self) -> Path:
        return self.home / ".config" / "kineticsync"

    @property
    def config_file(self) -> Path:
        return self.config_dir / "config.toml"

    @property
    def state_dir(self) -> Path:
        return self.home / ".local" / "state" / "kineticsync"

    @property
    def state_file(self) -> Path:
        return self.state_dir / "state.json"

    @property
    def backup_dir(self) -> Path:
        return self.state_dir / "backups"

    @property
    def repo_dir(self) -> Path:
        return self.home / ".local" / "share" / "kineticsync" / "repo"

    def expand(self, value: str) -> Path:
        text = value.strip()
        if text.startswith("~/"):
            return self.home / text[2:]
        if text == "~":
            return self.home
        path = Path(text)
        if path.is_absolute():
            return path
        return self.home / path

    def home_relative(self, value: str) -> str:
        path = self.expand(value)
        try:
            relative = path.resolve().relative_to(self.home.resolve())
        except (OSError, ValueError):
            return value
        return "~/" + relative.as_posix()
