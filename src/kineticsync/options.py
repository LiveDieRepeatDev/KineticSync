"""Backup selection stored in the KineticSync config file."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from kineticsync.paths import Paths
from kineticsync.toml_io import load_toml, write_toml

DEFAULT_KINETICWE = True
DEFAULT_NOCTALIA = True
DEFAULT_PLUGINS = True
DEFAULT_AVATAR = True
DEFAULT_CHOICES = False


@dataclass
class BackupOptions:
    kineticwe: bool = DEFAULT_KINETICWE
    noctalia: bool = DEFAULT_NOCTALIA
    plugins: bool = DEFAULT_PLUGINS
    avatar: bool = DEFAULT_AVATAR
    default_choices: bool = DEFAULT_CHOICES
    apps: list[str] = field(default_factory=list)

    def app_enabled(self, app_id: str) -> bool:
        return app_id in self.apps


def load_raw_config(paths: Paths) -> dict[str, Any]:
    return dict(load_toml(paths.config_file))


def save_raw_config(paths: Paths, data: dict[str, Any]) -> None:
    paths.config_dir.mkdir(parents=True, exist_ok=True)
    write_toml(paths.config_file, data)


def load_options(paths: Paths) -> BackupOptions:
    data = load_raw_config(paths)
    apps = data.get("backup_apps")
    selected: list[str] = []
    if isinstance(apps, list):
        for item in apps:
            text = str(item).strip()
            if text and text not in selected:
                selected.append(text)
    return BackupOptions(
        kineticwe=_as_bool(data.get("backup_kineticwe"), DEFAULT_KINETICWE),
        noctalia=_as_bool(data.get("backup_noctalia"), DEFAULT_NOCTALIA),
        plugins=_as_bool(data.get("backup_plugins"), DEFAULT_PLUGINS),
        avatar=_as_bool(data.get("backup_avatar"), DEFAULT_AVATAR),
        default_choices=_as_bool(data.get("backup_default_choices"), DEFAULT_CHOICES),
        apps=selected,
    )


def save_options(paths: Paths, options: BackupOptions) -> None:
    data = load_raw_config(paths)
    data["backup_kineticwe"] = options.kineticwe
    data["backup_noctalia"] = options.noctalia
    data["backup_plugins"] = options.plugins
    data["backup_avatar"] = options.avatar
    data["backup_default_choices"] = options.default_choices
    data["backup_apps"] = list(options.apps)
    save_raw_config(paths, data)


def _as_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"1", "true", "yes", "on"}:
            return True
        if lowered in {"0", "false", "no", "off"}:
            return False
    return default
