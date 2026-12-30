"""Collect the portable KineticWE and Noctalia settings snapshot."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

from kineticsync.apps import discover_default_apps, kdeglobals_files, mimeapps_files, parse_kde_defaults
from kineticsync.ini import dump_ini, parse_ini
from kineticsync.options import BackupOptions, load_options
from kineticsync.paths import Paths
from kineticsync.toml_io import dump_toml, load_toml

WHOLE_KINETIC_FILES = (
    "keybinds.kwe",
    "custom-keybinds.kwe",
    "kglobalaccelrc",
    "appearance.kwe",
    "rules.kwe",
)

PORTABLE_KINETICWE_KEYS = {
    "Desktops": {"Number", "Rows"},
    "Mouse": None,
    "Plugins": None,
    "Tiling": None,
    "Windows": None,
}

SKIP_DIR_NAMES = {".git", "__pycache__", ".pytest_cache", "node_modules", ".mypy_cache"}
SKIP_FILE_SUFFIXES = {".pyc", ".pyo"}
APP_SKIP_DIR_NAMES = SKIP_DIR_NAMES | {
    "Cache",
    "Code Cache",
    "GPUCache",
    "ShaderCache",
    "GrShaderCache",
    "DawnCache",
    "DawnGraphiteCache",
    "DawnWebGPUCache",
    "Crash Reports",
    "Crashpad",
    "BrowserMetrics",
    "DeferredBrowserMetrics",
    "component_crx_cache",
    "extensions_crx_cache",
    "optimization_guide_model_store",
    "Safe Browsing",
    "CertificateRevocation",
    "Crowd Deny",
    "PKIMetadata",
    "File System",
    "blob_storage",
    "Service Worker",
    "IndexedDB",
    "Session Storage",
    "Sessions",
    "Sessions_Encrypted",
    "Local Storage",
    "WebStorage",
    "Sync Data",
    "GCM Store",
    "Storage",
    "VideoDecodeStats",
}
APP_SKIP_FILE_NAMES = {
    "Cookies",
    "Cookies-journal",
    "Login Data",
    "Login Data-journal",
    "Login Data For Account",
    "History",
    "History-journal",
    "Favicons",
    "Favicons-journal",
    "Web Data",
    "Web Data-journal",
    "Network Action Predictor",
    "Network Action Predictor-journal",
    "Shortcuts",
    "Shortcuts-journal",
    "Top Sites",
    "Top Sites-journal",
    "Visited Links",
    "QuotaManager",
    "QuotaManager-journal",
    "cookies.sqlite",
    "cookies.sqlite-wal",
    "cookies.sqlite-shm",
    "ephy-history.db",
    "ephy-history.db-wal",
    "ephy-history.db-shm",
    "LOCK",
    "lockfile",
    "SingletonLock",
    "SingletonCookie",
    "SingletonSocket",
}
APP_SKIP_FILE_SUFFIXES = SKIP_FILE_SUFFIXES | {".log", "-journal"}
MAX_APP_FILE_BYTES = 4 * 1024 * 1024
DEFAULT_CHOICE_KEYS = ("TerminalApplication", "TerminalService", "BrowserApplication")

LOCKSCREEN_POSITION_KEYS = {
    "box_height",
    "box_width",
    "cx",
    "cy",
    "output",
    "placement_height",
    "placement_width",
    "rotation",
}


def export_snapshot(
    paths: Paths,
    dest: Path,
    options: BackupOptions | None = None,
) -> dict[str, Any]:
    options = options or load_options(paths)
    if dest.exists():
        _clear_snapshot(dest)
    dest.mkdir(parents=True, exist_ok=True)

    if options.kineticwe:
        _export_kineticwe(paths, dest)
    settings = load_toml(paths.noctalia_settings)
    if options.noctalia:
        portable_settings = portable_noctalia_settings(settings, paths)
        noctalia_dest = dest / "noctalia"
        noctalia_dest.mkdir(parents=True, exist_ok=True)
        (noctalia_dest / "settings.toml").write_text(dump_toml(portable_settings), encoding="utf-8")

    plugins = export_path_plugins(settings, paths, dest / "plugins") if options.plugins else []
    avatar = export_avatar(settings, paths, dest / "assets" / "avatar") if options.avatar else None
    default_choices = export_default_choices(paths, dest / "defaults") if options.default_choices else None
    apps = export_selected_apps(paths, dest / "apps", options)

    manifest = {
        "version": 1,
        "plugins": plugins,
        "avatar": avatar,
        "default_choices": default_choices,
        "apps": apps,
        "options": {
            "kineticwe": options.kineticwe,
            "noctalia": options.noctalia,
            "plugins": options.plugins,
            "avatar": options.avatar,
            "default_choices": options.default_choices,
            "apps": list(options.apps),
        },
    }
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def _export_kineticwe(paths: Paths, dest: Path) -> None:
    kinetic_dest = dest / "kineticwe"
    kinetic_dest.mkdir(parents=True, exist_ok=True)
    for name in WHOLE_KINETIC_FILES:
        source = paths.kinetic / name
        if source.is_file():
            shutil.copy2(source, kinetic_dest / name)

    shortcuts = paths.kinetic / "kglobalshortcutsrc"
    if shortcuts.is_file():
        document = parse_ini(shortcuts.read_text(encoding="utf-8"))
        document.remove("ActivityManager")
        (kinetic_dest / "kglobalshortcutsrc").write_text(dump_ini(document), encoding="utf-8")

    kineticwe = paths.kinetic / "kineticwe.kwe"
    if kineticwe.is_file():
        document = parse_ini(kineticwe.read_text(encoding="utf-8"))
        portable = parse_ini("")
        portable.preamble = [
            "# Portable KineticWE settings exported by KineticSync.",
            "# Desktop ids, tile trees, and Xwayland scale stay on each machine.",
        ]
        for section in document.sections:
            allowed = PORTABLE_KINETICWE_KEYS.get(section.name, False)
            if allowed is False:
                continue
            target = portable.ensure(section.name)
            for key, value in section.entries:
                if allowed is None or key in allowed:
                    target.set(key, value)
        (kinetic_dest / "kineticwe.kwe").write_text(dump_ini(portable), encoding="utf-8")


def portable_noctalia_settings(settings: dict[str, Any], paths: Paths) -> dict[str, Any]:
    portable: dict[str, Any] = {}
    for key in ("config_version", "audio", "bar", "plugin_settings", "plugins", "widget"):
        if key in settings:
            portable[key] = _normalize_value(settings[key], paths)

    shell = settings.get("shell")
    if isinstance(shell, dict):
        portable["shell"] = _normalize_value(dict(shell), paths)

    wallpaper = settings.get("wallpaper")
    if isinstance(wallpaper, dict) and isinstance(wallpaper.get("default"), dict):
        portable["wallpaper"] = {"default": _normalize_value(dict(wallpaper["default"]), paths)}

    lockscreen = settings.get("lockscreen_widgets")
    if isinstance(lockscreen, dict):
        portable_lock: dict[str, Any] = {}
        for key in ("enabled", "schema_version", "grid"):
            if key in lockscreen:
                portable_lock[key] = lockscreen[key]
        widgets = lockscreen.get("widget")
        if isinstance(widgets, dict):
            portable_widgets: dict[str, Any] = {}
            for widget_id, widget in widgets.items():
                if not isinstance(widget, dict):
                    continue
                look: dict[str, Any] = {}
                if "type" in widget:
                    look["type"] = widget["type"]
                if isinstance(widget.get("settings"), dict):
                    look["settings"] = widget["settings"]
                if look:
                    portable_widgets[widget_id] = look
            if portable_widgets:
                portable_lock["widget"] = portable_widgets
        if portable_lock:
            portable["lockscreen_widgets"] = portable_lock
    return portable


def export_path_plugins(settings: dict[str, Any], paths: Paths, dest: Path) -> list[dict[str, str]]:
    exported: list[dict[str, str]] = []
    plugins = settings.get("plugins")
    sources = plugins.get("source") if isinstance(plugins, dict) else None
    if not isinstance(sources, list):
        return exported

    dest.mkdir(parents=True, exist_ok=True)
    used_names: set[str] = set()
    for source in sources:
        if not isinstance(source, dict) or source.get("kind") != "path":
            continue
        location = str(source.get("location") or "")
        if not location:
            continue
        folder = paths.expand(location)
        if not folder.is_dir():
            continue
        name = _plugin_store_name(location, used_names)
        used_names.add(name)
        copy_plugin_tree(folder, dest / name)
        exported.append(
            {
                "name": name,
                "location": paths.home_relative(location) if _under_home(paths, location) else location,
                "source_name": str(source.get("name") or name),
            }
        )
    return exported


def export_avatar(settings: dict[str, Any], paths: Paths, dest: Path) -> dict[str, str] | None:
    shell = settings.get("shell")
    if not isinstance(shell, dict):
        return None
    avatar = shell.get("avatar_path")
    if not isinstance(avatar, str) or not avatar:
        return None
    source = paths.expand(avatar)
    if not source.is_file():
        return None
    dest.mkdir(parents=True, exist_ok=True)
    stored = dest / source.name
    shutil.copy2(source, stored)
    relative = paths.home_relative(str(source))
    return {
        "relative": relative,
        "stored": f"assets/avatar/{source.name}",
    }


def copy_plugin_tree(source: Path, dest: Path) -> None:
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)
    for path in source.rglob("*"):
        relative = path.relative_to(source)
        if any(part in SKIP_DIR_NAMES for part in relative.parts):
            continue
        if path.is_dir():
            (dest / relative).mkdir(parents=True, exist_ok=True)
            continue
        if path.suffix in SKIP_FILE_SUFFIXES:
            continue
        target = dest / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)


def export_default_choices(paths: Paths, dest: Path) -> dict[str, Any] | None:
    exported_mime: list[str] = []
    dest.mkdir(parents=True, exist_ok=True)
    for source in mimeapps_files(paths):
        relative = paths.home_relative(str(source))
        stored = dest / "mimeapps" / source.name
        stored.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, stored)
        exported_mime.append(relative)

    kde_values: dict[str, str] = {}
    for source in kdeglobals_files(paths):
        kde_values.update(parse_kde_defaults(source))
    if kde_values:
        document = parse_ini("")
        section = document.ensure("General")
        for key in DEFAULT_CHOICE_KEYS:
            if key in kde_values:
                section.set(key, kde_values[key])
        (dest / "kde-defaults").write_text(dump_ini(document), encoding="utf-8")

    if not exported_mime and not kde_values:
        if dest.exists():
            shutil.rmtree(dest)
        return None
    return {"mimeapps": exported_mime, "kdeglobals": bool(kde_values)}


def export_selected_apps(paths: Paths, dest: Path, options: BackupOptions) -> list[dict[str, Any]]:
    exported: list[dict[str, Any]] = []
    if not options.apps:
        return exported
    discovered = {app.id: app for app in discover_default_apps(paths)}
    dest.mkdir(parents=True, exist_ok=True)
    for app_id in options.apps:
        app = discovered.get(app_id)
        if app is None or not app.config_paths:
            continue
        app_dest = dest / _safe_app_dir(app_id)
        stored: list[str] = []
        for source in app.config_paths:
            relative = paths.home_relative(str(source))
            target = app_dest / "tree" / relative.removeprefix("~/")
            if source.is_dir():
                copy_app_tree(source, target)
            elif source.is_file() and _keep_app_file(source):
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
            else:
                continue
            stored.append(relative)
        if not stored:
            continue
        exported.append(
            {
                "id": app_id,
                "name": app.name,
                "roles": list(app.roles),
                "paths": stored,
                "store": f"apps/{_safe_app_dir(app_id)}",
            }
        )
    return exported


def copy_app_tree(source: Path, dest: Path) -> None:
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)
    for path in source.rglob("*"):
        relative = path.relative_to(source)
        if any(part in APP_SKIP_DIR_NAMES for part in relative.parts):
            continue
        if path.is_dir():
            (dest / relative).mkdir(parents=True, exist_ok=True)
            continue
        if not _keep_app_file(path):
            continue
        target = dest / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)


def _keep_app_file(path: Path) -> bool:
    if path.name in APP_SKIP_FILE_NAMES:
        return False
    if path.suffix in APP_SKIP_FILE_SUFFIXES or path.name.endswith("-journal"):
        return False
    try:
        if path.stat().st_size > MAX_APP_FILE_BYTES:
            return False
    except OSError:
        return False
    return path.is_file()


def _safe_app_dir(app_id: str) -> str:
    cleaned = "".join(char if char.isalnum() or char in "._-" else "-" for char in app_id)
    return cleaned or "app"


SNAPSHOT_ROOTS = ("manifest.json", "kineticwe", "noctalia", "plugins", "assets", "defaults", "apps")


def snapshot_hash(root: Path) -> str:
    digest = hashlib.sha256()
    if not root.exists():
        return digest.hexdigest()
    files: list[Path] = []
    for name in SNAPSHOT_ROOTS:
        path = root / name
        if path.is_file():
            files.append(path)
        elif path.is_dir():
            files.extend(child for child in path.rglob("*") if child.is_file())
    for path in sorted(files, key=lambda item: item.relative_to(root).as_posix()):
        relative = path.relative_to(root).as_posix()
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def live_snapshot_hash(paths: Paths, options: BackupOptions | None = None) -> str:
    staging = paths.state_dir / "live-snapshot"
    export_snapshot(paths, staging, options=options)
    return snapshot_hash(staging)


def _clear_snapshot(dest: Path) -> None:
    for child in dest.iterdir():
        if child.name == ".git":
            continue
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()


def _normalize_value(value: Any, paths: Paths) -> Any:
    if isinstance(value, str) and _looks_like_path(value):
        if _under_home(paths, value):
            return paths.home_relative(value)
        return value
    if isinstance(value, list):
        return [_normalize_value(item, paths) for item in value]
    if isinstance(value, dict):
        return {key: _normalize_value(item, paths) for key, item in value.items()}
    return value


def _looks_like_path(value: str) -> bool:
    return value.startswith("/") or value.startswith("~/") or value.startswith("~")


def _under_home(paths: Paths, value: str) -> bool:
    try:
        paths.expand(value).resolve().relative_to(paths.home.resolve())
    except (OSError, ValueError):
        return False
    return True


def _plugin_store_name(location: str, used: set[str]) -> str:
    name = Path(location.rstrip("/")).name or "plugin"
    if name not in used:
        return name
    index = 2
    while f"{name}-{index}" in used:
        index += 1
    return f"{name}-{index}"
