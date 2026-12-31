"""Apply a KineticSync snapshot while keeping machine-local settings."""

from __future__ import annotations

import json
import shutil
from copy import deepcopy
from pathlib import Path
from typing import Any

from kineticsync.ini import dump_ini, parse_ini
from kineticsync.options import BackupOptions, load_options
from kineticsync.paths import Paths
from kineticsync.snapshot import (
    DEFAULT_CHOICE_KEYS,
    PORTABLE_KINETICWE_KEYS,
    WHOLE_KINETIC_FILES,
)
from kineticsync.toml_io import load_toml, write_toml


def apply_snapshot(
    paths: Paths,
    source: Path,
    options: BackupOptions | None = None,
) -> list[str]:
    options = options or load_options(paths)
    changed: list[str] = []
    paths.kinetic.mkdir(parents=True, exist_ok=True)
    manifest = _load_manifest(source)

    if options.kineticwe:
        kinetic_src = source / "kineticwe"
        for name in WHOLE_KINETIC_FILES:
            incoming = kinetic_src / name
            if incoming.is_file():
                _write_if_changed(paths.kinetic / name, incoming.read_text(encoding="utf-8"), changed)

        shortcuts = kinetic_src / "kglobalshortcutsrc"
        if shortcuts.is_file():
            merged = merge_shortcuts(
                _read_text(paths.kinetic / "kglobalshortcutsrc"),
                shortcuts.read_text(encoding="utf-8"),
            )
            _write_if_changed(paths.kinetic / "kglobalshortcutsrc", merged, changed)

        kineticwe = kinetic_src / "kineticwe.kwe"
        if kineticwe.is_file():
            merged = merge_kineticwe(
                _read_text(paths.kinetic / "kineticwe.kwe"),
                kineticwe.read_text(encoding="utf-8"),
            )
            _write_if_changed(paths.kinetic / "kineticwe.kwe", merged, changed)

    if options.plugins:
        restore_plugins(paths, source, manifest, changed)
    if options.avatar:
        restore_avatar(paths, source, manifest, changed)

    settings_src = source / "noctalia" / "settings.toml"
    if options.noctalia and settings_src.is_file():
        local = load_toml(paths.noctalia_settings)
        remote = load_toml(settings_src)
        merged_settings = merge_noctalia_settings(local, remote, paths)
        if merged_settings != local:
            write_toml(paths.noctalia_settings, merged_settings)
            changed.append(str(paths.noctalia_settings))

    if options.default_choices:
        restore_default_choices(paths, source, changed)
    restore_selected_apps(paths, source, manifest, options, changed)
    return changed


def merge_shortcuts(local_text: str, remote_text: str) -> str:
    local = parse_ini(local_text)
    remote = parse_ini(remote_text)
    activity = local.section("ActivityManager")
    remote.remove("ActivityManager")
    if activity is not None:
        remote.sections.insert(0, activity)
        if local.preamble and not remote.preamble:
            remote.preamble = list(local.preamble)
    return dump_ini(remote)


def merge_kineticwe(local_text: str, remote_text: str) -> str:
    local = parse_ini(local_text) if local_text.strip() else parse_ini("")
    remote = parse_ini(remote_text)
    for section in remote.sections:
        allowed = PORTABLE_KINETICWE_KEYS.get(section.name, False)
        if allowed is False:
            continue
        target = local.ensure(section.name)
        for key, value in section.entries:
            if allowed is None or key in allowed:
                target.set(key, value)
    return dump_ini(local)


def merge_noctalia_settings(
    local: dict[str, Any],
    remote: dict[str, Any],
    paths: Paths,
) -> dict[str, Any]:
    merged = deepcopy(local) if local else {}
    for key in ("config_version", "audio", "bar", "plugin_settings", "plugins", "widget"):
        if key in remote:
            merged[key] = deepcopy(remote[key])

    if isinstance(remote.get("shell"), dict):
        shell = dict(merged.get("shell") or {})
        for key, value in remote["shell"].items():
            if key == "avatar_path":
                continue
            shell[key] = deepcopy(value)
        merged["shell"] = shell

    remote_wallpaper = remote.get("wallpaper")
    if isinstance(remote_wallpaper, dict) and isinstance(remote_wallpaper.get("default"), dict):
        wallpaper = dict(merged.get("wallpaper") or {})
        candidate = dict(remote_wallpaper["default"])
        path_value = candidate.get("path")
        if isinstance(path_value, str) and not _path_available(paths, path_value):
            local_default = (local.get("wallpaper") or {}).get("default") if isinstance(local.get("wallpaper"), dict) else None
            if isinstance(local_default, dict):
                wallpaper["default"] = deepcopy(local_default)
            else:
                wallpaper.pop("default", None)
        else:
            wallpaper["default"] = _expand_paths(candidate, paths)
        merged["wallpaper"] = wallpaper

    _merge_lockscreen(merged, local, remote)
    _restore_avatar_path(merged, local, remote, paths)
    _expand_plugin_locations(merged, paths)
    return merged


def restore_plugins(
    paths: Paths,
    source: Path,
    manifest: dict[str, Any],
    changed: list[str] | None = None,
) -> None:
    plugins_root = source / "plugins"
    for plugin in manifest.get("plugins") or []:
        if not isinstance(plugin, dict):
            continue
        name = str(plugin.get("name") or "")
        location = str(plugin.get("location") or "")
        stored = plugins_root / name
        if not name or not location or not stored.is_dir():
            continue
        dest = paths.expand(location)
        dest.mkdir(parents=True, exist_ok=True)
        if _replace_plugin_files(stored, dest) and changed is not None:
            changed.append(str(dest))


def restore_default_choices(paths: Paths, source: Path, changed: list[str]) -> None:
    defaults = source / "defaults"
    mime_dir = defaults / "mimeapps"
    if mime_dir.is_dir():
        for incoming in mime_dir.iterdir():
            if not incoming.is_file():
                continue
            dest = paths.config_home / incoming.name
            _write_if_changed(dest, incoming.read_text(encoding="utf-8"), changed)

    kde_src = defaults / "kde-defaults"
    if not kde_src.is_file():
        return
    incoming = parse_ini(kde_src.read_text(encoding="utf-8"))
    incoming_general = incoming.section("General")
    if incoming_general is None:
        return
    local_text = _read_text(paths.kdeglobals)
    local = parse_ini(local_text) if local_text.strip() else parse_ini("")
    target = local.ensure("General")
    for key in DEFAULT_CHOICE_KEYS:
        value = incoming_general.get(key)
        if value is not None:
            target.set(key, value)
    _write_if_changed(paths.kdeglobals, dump_ini(local), changed)


def restore_selected_apps(
    paths: Paths,
    source: Path,
    manifest: dict[str, Any],
    options: BackupOptions,
    changed: list[str],
) -> None:
    for app in manifest.get("apps") or []:
        if not isinstance(app, dict):
            continue
        app_id = str(app.get("id") or "")
        if not app_id or not options.app_enabled(app_id):
            continue
        store = source / str(app.get("store") or f"apps/{app_id}")
        tree = store / "tree"
        if not tree.is_dir():
            continue
        for incoming in tree.rglob("*"):
            if not incoming.is_file():
                continue
            relative = incoming.relative_to(tree)
            dest = paths.home / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.is_file() and dest.read_bytes() == incoming.read_bytes():
                continue
            shutil.copy2(incoming, dest)
            changed.append(str(dest))


def restore_avatar(
    paths: Paths,
    source: Path,
    manifest: dict[str, Any],
    changed: list[str] | None = None,
) -> None:
    avatar = manifest.get("avatar")
    if not isinstance(avatar, dict):
        return
    stored = source / str(avatar.get("stored") or "")
    relative = str(avatar.get("relative") or "")
    if not stored.is_file() or not relative:
        return
    dest = paths.expand(relative)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file() and dest.read_bytes() == stored.read_bytes():
        return
    shutil.copy2(stored, dest)
    if changed is not None:
        changed.append(str(dest))


def _merge_lockscreen(merged: dict[str, Any], local: dict[str, Any], remote: dict[str, Any]) -> None:
    remote_lock = remote.get("lockscreen_widgets")
    if not isinstance(remote_lock, dict):
        return
    local_lock = local.get("lockscreen_widgets") if isinstance(local.get("lockscreen_widgets"), dict) else {}
    result = dict(merged.get("lockscreen_widgets") or local_lock or {})
    for key in ("enabled", "schema_version", "grid"):
        if key in remote_lock:
            result[key] = deepcopy(remote_lock[key])
    if "widget_order" in local_lock:
        result["widget_order"] = deepcopy(local_lock["widget_order"])
    elif "widget_order" in remote_lock:
        result["widget_order"] = deepcopy(remote_lock["widget_order"])

    local_widgets = local_lock.get("widget") if isinstance(local_lock.get("widget"), dict) else {}
    remote_widgets = remote_lock.get("widget") if isinstance(remote_lock.get("widget"), dict) else {}
    widgets = deepcopy(local_widgets)
    for widget_id, remote_widget in remote_widgets.items():
        if not isinstance(remote_widget, dict):
            continue
        current = dict(widgets.get(widget_id) or {})
        if "type" in remote_widget:
            current["type"] = remote_widget["type"]
        if isinstance(remote_widget.get("settings"), dict):
            current["settings"] = deepcopy(remote_widget["settings"])
        widgets[widget_id] = current
    if widgets:
        result["widget"] = widgets
    merged["lockscreen_widgets"] = result


def _restore_avatar_path(
    merged: dict[str, Any],
    local: dict[str, Any],
    remote: dict[str, Any],
    paths: Paths,
) -> None:
    shell = dict(merged.get("shell") or {})
    remote_shell = remote.get("shell") if isinstance(remote.get("shell"), dict) else {}
    local_shell = local.get("shell") if isinstance(local.get("shell"), dict) else {}
    remote_avatar = remote_shell.get("avatar_path")
    if isinstance(remote_avatar, str) and _path_available(paths, remote_avatar):
        shell["avatar_path"] = str(paths.expand(remote_avatar))
    elif "avatar_path" in local_shell:
        shell["avatar_path"] = local_shell["avatar_path"]
    if shell:
        merged["shell"] = shell


def _expand_plugin_locations(merged: dict[str, Any], paths: Paths) -> None:
    plugins = merged.get("plugins")
    if not isinstance(plugins, dict):
        return
    sources = plugins.get("source")
    if not isinstance(sources, list):
        return
    for source in sources:
        if isinstance(source, dict) and source.get("kind") == "path" and isinstance(source.get("location"), str):
            source["location"] = paths.home_relative(source["location"])


def _replace_plugin_files(source: Path, dest: Path) -> bool:
    incoming = {
        path.relative_to(source).as_posix()
        for path in source.rglob("*")
        if path.is_file()
    }
    changed = False
    for path in list(dest.rglob("*")):
        relative = path.relative_to(dest)
        if any(part == ".git" for part in relative.parts):
            continue
        if path.is_file() and relative.as_posix() not in incoming:
            path.unlink()
            changed = True
    if copy_plugin_tree_into(source, dest):
        changed = True
    _remove_empty_dirs(dest)
    return changed


def copy_plugin_tree_into(source: Path, dest: Path) -> bool:
    changed = False
    for path in source.rglob("*"):
        relative = path.relative_to(source)
        target = dest / relative
        if path.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.is_file() and target.read_bytes() == path.read_bytes():
                continue
            shutil.copy2(path, target)
            changed = True
    return changed


def _remove_empty_dirs(root: Path) -> None:
    for path in sorted(root.rglob("*"), reverse=True):
        if path.is_dir() and path.name != ".git" and not any(path.iterdir()):
            path.rmdir()


def _path_available(paths: Paths, value: str) -> bool:
    if not (value.startswith("/") or value.startswith("~")):
        return True
    return paths.expand(value).exists()


def _expand_paths(value: Any, paths: Paths) -> Any:
    if isinstance(value, str) and (value.startswith("~/") or value == "~"):
        return str(paths.expand(value))
    if isinstance(value, list):
        return [_expand_paths(item, paths) for item in value]
    if isinstance(value, dict):
        return {key: _expand_paths(item, paths) for key, item in value.items()}
    return value


def _write_if_changed(path: Path, text: str, changed: list[str]) -> None:
    before = path.read_text(encoding="utf-8") if path.is_file() else None
    if before == text:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    changed.append(str(path))


def _read_text(path: Path) -> str:
    if path.is_file():
        return path.read_text(encoding="utf-8")
    return ""


def _load_manifest(source: Path) -> dict[str, Any]:
    manifest_path = source / "manifest.json"
    if not manifest_path.is_file():
        return {}
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}
