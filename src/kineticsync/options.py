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
DEFAULT_SYNC_DAYS = 0
DEFAULT_SYNC_HOURS = 1
MAX_SYNC_DAYS = 365
MAX_SYNC_HOURS = 23


@dataclass
class BackupOptions:
    kineticwe: bool = DEFAULT_KINETICWE
    noctalia: bool = DEFAULT_NOCTALIA
    plugins: bool = DEFAULT_PLUGINS
    avatar: bool = DEFAULT_AVATAR
    default_choices: bool = DEFAULT_CHOICES
    apps: list[str] = field(default_factory=list)
    sync_days: int = DEFAULT_SYNC_DAYS
    sync_hours: int = DEFAULT_SYNC_HOURS
    automatic_paused: bool = False

    def app_enabled(self, app_id: str) -> bool:
        return app_id in self.apps

    def interval_label(self) -> str:
        return format_interval(self.sync_days, self.sync_hours)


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
    days, hours = normalize_interval(
        _as_int(data.get("sync_interval_days"), DEFAULT_SYNC_DAYS, 0, MAX_SYNC_DAYS),
        _as_int(data.get("sync_interval_hours"), DEFAULT_SYNC_HOURS, 0, MAX_SYNC_HOURS),
    )
    return BackupOptions(
        kineticwe=_as_bool(data.get("backup_kineticwe"), DEFAULT_KINETICWE),
        noctalia=_as_bool(data.get("backup_noctalia"), DEFAULT_NOCTALIA),
        plugins=_as_bool(data.get("backup_plugins"), DEFAULT_PLUGINS),
        avatar=_as_bool(data.get("backup_avatar"), DEFAULT_AVATAR),
        default_choices=_as_bool(data.get("backup_default_choices"), DEFAULT_CHOICES),
        apps=selected,
        sync_days=days,
        sync_hours=hours,
        automatic_paused=_as_bool(data.get("automatic_paused"), False),
    )


def save_options(paths: Paths, options: BackupOptions) -> None:
    data = load_raw_config(paths)
    data["backup_kineticwe"] = options.kineticwe
    data["backup_noctalia"] = options.noctalia
    data["backup_plugins"] = options.plugins
    data["backup_avatar"] = options.avatar
    data["backup_default_choices"] = options.default_choices
    data["backup_apps"] = list(options.apps)
    days, hours = normalize_interval(options.sync_days, options.sync_hours)
    data["sync_interval_days"] = days
    data["sync_interval_hours"] = hours
    data["automatic_paused"] = bool(options.automatic_paused)
    save_raw_config(paths, data)


def save_interval(paths: Paths, days: int, hours: int) -> tuple[int, int]:
    options = load_options(paths)
    options.sync_days, options.sync_hours = normalize_interval(days, hours)
    save_options(paths, options)
    return options.sync_days, options.sync_hours


def save_paused(paths: Paths, paused: bool) -> None:
    options = load_options(paths)
    options.automatic_paused = paused
    save_options(paths, options)


def normalize_interval(days: int, hours: int) -> tuple[int, int]:
    days = max(0, min(MAX_SYNC_DAYS, int(days)))
    hours = max(0, min(MAX_SYNC_HOURS, int(hours)))
    if days == 0 and hours == 0:
        hours = 1
    return days, hours


def interval_seconds(days: int, hours: int) -> int:
    days, hours = normalize_interval(days, hours)
    return days * 86400 + hours * 3600


def systemd_interval(days: int, hours: int) -> str:
    return f"{interval_seconds(days, hours)}s"


def format_interval(days: int, hours: int) -> str:
    days, hours = normalize_interval(days, hours)
    parts: list[str] = []
    if days:
        parts.append("1 day" if days == 1 else f"{days} days")
    if hours:
        parts.append("1 hour" if hours == 1 else f"{hours} hours")
    return " and ".join(parts)


def _as_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, number))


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
