"""Install and manage KineticSync automatic sync units."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from kineticsync.apps import discover_default_apps, kdeglobals_files, mimeapps_files
from kineticsync.options import load_options, save_paused, systemd_interval
from kineticsync.paths import Paths

UNIT_DIR = Path.home() / ".config" / "systemd" / "user"
SERVICE_NAME = "kineticsync.service"
PATH_NAME = "kineticsync.path"
TIMER_NAME = "kineticsync.timer"
APPLET_NAME = "kineticsync-applet.service"


def executable_path() -> str:
    found = shutil.which("kineticsync")
    if found:
        return found
    local_bin = Path.home() / ".local" / "bin" / "kineticsync"
    if local_bin.is_file():
        return str(local_bin)
    argv0 = Path(sys.argv[0]).resolve()
    if argv0.name == "kineticsync" and argv0.is_file():
        return str(argv0)
    return f"{sys.executable} -m kineticsync"


def _systemctl(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["systemctl", "--user", *args],
        check=False,
        text=True,
        capture_output=True,
    )


def _write_if_changed(path: Path, contents: str) -> None:
    if path.exists() and path.read_text(encoding="utf-8") == contents:
        return
    path.write_text(contents, encoding="utf-8")


def watch_paths(paths: Paths | None = None) -> list[Path]:
    paths = paths or Paths.default()
    watched = [
        paths.kinetic / "keybinds.kwe",
        paths.kinetic / "custom-keybinds.kwe",
        paths.kinetic / "kglobalshortcutsrc",
        paths.kinetic / "kglobalaccelrc",
        paths.kinetic / "appearance.kwe",
        paths.kinetic / "rules.kwe",
        paths.kinetic / "kineticwe.kwe",
        paths.noctalia_settings,
    ]
    options = load_options(paths)
    if not options.kineticwe:
        watched = [path for path in watched if path == paths.noctalia_settings]
    if not options.noctalia and not options.plugins and not options.avatar:
        watched = [path for path in watched if path != paths.noctalia_settings]
    settings = paths.noctalia_settings
    if (options.plugins or options.noctalia or options.avatar) and settings.is_file():
        from kineticsync.toml_io import load_toml

        data = load_toml(settings)
        plugins = data.get("plugins")
        sources = plugins.get("source") if isinstance(plugins, dict) else None
        if options.plugins and isinstance(sources, list):
            for source in sources:
                if isinstance(source, dict) and source.get("kind") == "path":
                    location = str(source.get("location") or "")
                    if location:
                        watched.append(paths.expand(location))
    if options.default_choices:
        watched.extend(kdeglobals_files(paths))
        watched.extend(mimeapps_files(paths))
    if options.apps:
        discovered = {app.id: app for app in discover_default_apps(paths)}
        for app_id in options.apps:
            app = discovered.get(app_id)
            if app is None:
                continue
            watched.extend(app.config_paths)
        watched.extend(kdeglobals_files(paths))
        watched.extend(mimeapps_files(paths))
    unique: list[Path] = []
    seen: set[Path] = set()
    for path in watched:
        if path in seen:
            continue
        seen.add(path)
        unique.append(path)
    return unique


def write_units(executable: str | None = None) -> list[Path]:
    executable = executable or executable_path()
    UNIT_DIR.mkdir(parents=True, exist_ok=True)

    service = UNIT_DIR / SERVICE_NAME
    _write_if_changed(
        service,
        "\n".join(
            [
                "[Unit]",
                "Description=Sync KineticWE and Noctalia settings with GitHub",
                "After=network-online.target",
                "",
                "[Service]",
                "Type=oneshot",
                f"ExecStart={executable} sync --auto",
                "",
            ]
        ),
    )

    watches: list[str] = []
    for path in watch_paths():
        line = f"PathModified={path}" if path.is_file() else f"PathChanged={path}"
        if line not in watches:
            watches.append(line)

    path_unit = UNIT_DIR / PATH_NAME
    _write_if_changed(
        path_unit,
        "\n".join(
            [
                "[Unit]",
                "Description=Watch KineticWE and Noctalia settings for KineticSync",
                "",
                "[Path]",
                *watches,
                "",
                "[Install]",
                "WantedBy=default.target",
                "",
            ]
        ),
    )

    options = load_options(Paths.default())
    timer = UNIT_DIR / TIMER_NAME
    _write_if_changed(
        timer,
        "\n".join(
            [
                "[Unit]",
                "Description=Periodically sync KineticWE and Noctalia settings",
                "",
                "[Timer]",
                "OnStartupSec=45s",
                f"OnUnitActiveSec={systemd_interval(options.sync_days, options.sync_hours)}",
                "Persistent=true",
                "",
                "[Install]",
                "WantedBy=timers.target",
                "",
            ]
        ),
    )

    applet = UNIT_DIR / APPLET_NAME
    _write_if_changed(
        applet,
        "\n".join(
            [
                "[Unit]",
                "Description=KineticSync tray applet",
                "PartOf=graphical-session.target",
                "After=graphical-session.target",
                "",
                "[Service]",
                f"ExecStart={executable} applet",
                "Restart=on-failure",
                "",
                "[Install]",
                "WantedBy=graphical-session.target",
                "",
            ]
        ),
    )
    return [service, path_unit, timer, applet]


def reload_units() -> None:
    timer_path = UNIT_DIR / TIMER_NAME
    before = timer_path.read_text(encoding="utf-8") if timer_path.is_file() else ""
    write_units()
    _systemctl("daemon-reload")
    snapshot = status_snapshot()
    if not snapshot.get("automatic_enabled"):
        return
    _systemctl("restart", PATH_NAME)
    after = timer_path.read_text(encoding="utf-8") if timer_path.is_file() else ""
    if after != before or _systemctl("is-active", TIMER_NAME).stdout.strip() != "active":
        _systemctl("restart", TIMER_NAME)


def refresh_timer() -> None:
    timer_path = UNIT_DIR / TIMER_NAME
    before = timer_path.read_text(encoding="utf-8") if timer_path.is_file() else ""
    write_units()
    _systemctl("daemon-reload")
    if not status_snapshot().get("automatic_enabled"):
        return
    after = timer_path.read_text(encoding="utf-8") if timer_path.is_file() else ""
    active = _systemctl("is-active", TIMER_NAME).stdout.strip() == "active"
    if after != before or not active:
        _systemctl("reset-failed", TIMER_NAME)
        _systemctl("restart", TIMER_NAME)


def enable() -> None:
    save_paused(Paths.default(), False)
    write_units()
    _systemctl("daemon-reload")
    _systemctl("reset-failed", PATH_NAME, TIMER_NAME)
    path_result = _systemctl("enable", "--now", PATH_NAME)
    timer_result = _systemctl("enable", "--now", TIMER_NAME)
    applet_result = _systemctl("enable", "--now", APPLET_NAME)
    for result in (path_result, timer_result):
        if result.returncode != 0:
            message = (result.stderr or result.stdout).strip()
            raise RuntimeError(message or "systemctl --user failed")
    if applet_result.returncode != 0:
        start_applet()


def pause() -> None:
    write_units()
    _systemctl("daemon-reload")
    _systemctl("disable", "--now", PATH_NAME, TIMER_NAME)
    _systemctl("stop", SERVICE_NAME)
    save_paused(Paths.default(), True)


def disable() -> None:
    _systemctl("disable", "--now", PATH_NAME, TIMER_NAME)
    _systemctl("stop", SERVICE_NAME)
    save_paused(Paths.default(), False)
    for name in (SERVICE_NAME, PATH_NAME, TIMER_NAME):
        target = UNIT_DIR / name
        if target.exists():
            target.unlink()
    _systemctl("daemon-reload")


def start_applet() -> None:
    if applet_running():
        return
    write_units()
    _systemctl("daemon-reload")
    result = _systemctl("enable", "--now", APPLET_NAME)
    if result.returncode == 0 and applet_running():
        return
    subprocess.Popen(
        [*executable_argv(), "applet"],
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def applet_running() -> bool:
    if _systemctl("is-active", APPLET_NAME).stdout.strip() == "active":
        return True
    lock = Paths.default().state_dir / "applet.lock"
    if not lock.is_file():
        return False
    try:
        pid = int(lock.read_text(encoding="utf-8").strip() or "0")
    except ValueError:
        return False
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def executable_argv() -> list[str]:
    executable = executable_path()
    if executable.endswith(" -m kineticsync"):
        return [sys.executable, "-m", "kineticsync"]
    return [executable]


def unit_state(name: str) -> dict[str, str]:
    enabled = _systemctl("is-enabled", name).stdout.strip() or "unknown"
    active = _systemctl("is-active", name).stdout.strip() or "unknown"
    return {"name": name, "enabled": enabled, "active": active}


def status_snapshot() -> dict[str, object]:
    units = [unit_state(name) for name in (PATH_NAME, TIMER_NAME, SERVICE_NAME, APPLET_NAME)]
    path_enabled = units[0]["enabled"] == "enabled"
    timer_enabled = units[1]["enabled"] == "enabled"
    options = load_options(Paths.default())
    paused = bool(options.automatic_paused) and not (path_enabled and timer_enabled)
    return {
        "available": user_systemd_available(),
        "automatic_enabled": path_enabled and timer_enabled and not paused,
        "automatic_paused": paused,
        "interval": options.interval_label(),
        "units": units,
    }


def status() -> str:
    snapshot = status_snapshot()
    if snapshot["automatic_enabled"]:
        state = "enabled"
    elif snapshot["automatic_paused"]:
        state = "paused"
    else:
        state = "disabled"
    lines = [
        f"automatic sync: {state}",
        f"sync interval: {snapshot['interval']}",
    ]
    for unit in snapshot["units"]:
        lines.append(
            f"{unit['name']}: enabled={unit['enabled']} active={unit['active']}"
        )
    return "\n".join(lines)


def user_systemd_available() -> bool:
    if not shutil.which("systemctl"):
        return False
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    return bool(runtime)
