"""Discover default apps from the current user's KineticWE and Noctalia files."""

from __future__ import annotations

import os
import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path

from kineticsync.ini import parse_ini
from kineticsync.paths import Paths

# MIME keys written by the KineticWE / Noctalia Default Apps page.
DEFAULT_APP_ROLES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Web browser", ("x-scheme-handler/http", "x-scheme-handler/https", "text/html")),
    ("Email client", ("x-scheme-handler/mailto",)),
    ("Phone numbers", ("x-scheme-handler/tel",)),
    ("Image viewer", ("image/png", "image/jpeg", "image/gif", "image/webp", "image/bmp")),
    ("Music player", ("audio/mpeg", "audio/x-flac", "audio/ogg", "audio/wav")),
    ("Video player", ("video/mp4", "video/x-matroska", "video/webm", "video/ogg")),
    ("Text editor", ("text/plain",)),
    ("PDF viewer", ("application/pdf",)),
    ("File manager", ("inode/directory",)),
    ("Archive manager", ("application/zip", "application/x-tar", "application/gzip", "application/x-7z-compressed")),
    ("Calendar", ("x-scheme-handler/webcal", "x-scheme-handler/caldav")),
    ("Maps", ("x-scheme-handler/geo",)),
)

GENERIC_TOKENS = {
    "app",
    "application",
    "archive",
    "audio",
    "browser",
    "client",
    "desktop",
    "editor",
    "email",
    "emulator",
    "file",
    "gnome",
    "gtk",
    "handler",
    "image",
    "kde",
    "mail",
    "manager",
    "org",
    "pdf",
    "player",
    "qt",
    "scheme",
    "stable",
    "terminal",
    "text",
    "video",
    "viewer",
    "web",
    "xfce",
}

SKIP_CONFIG_NAMES = {
    "autostart",
    "dconf",
    "gtk-3.0",
    "gtk-4.0",
    "kdeglobals",
    "kineticwe",
    "kineticsync",
    "mimeapps.list",
    "pulse",
    "systemd",
}

DESKTOP_FIELD = re.compile(r"%(?:[fFuUdDnNickvm])")
ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


@dataclass
class DesktopApp:
    desktop_id: str
    name: str
    command: str
    desktop_file: Path | None = None
    flatpak_id: str = ""


@dataclass
class DefaultApp:
    id: str
    name: str
    roles: list[str] = field(default_factory=list)
    desktop_id: str = ""
    command: str = ""
    config_paths: list[Path] = field(default_factory=list)

    @property
    def subtitle(self) -> str:
        roles = ", ".join(self.roles) if self.roles else "Default app"
        if self.config_paths:
            return roles
        return f"{roles} · no config files found"


def discover_default_apps(paths: Paths) -> list[DefaultApp]:
    found: dict[str, DefaultApp] = {}
    for role, desktop_id, command in _iter_configured_defaults(paths):
        resolved = resolve_app(paths, desktop_id or command)
        app_id = _app_id(resolved, desktop_id, command)
        current = found.get(app_id)
        if current is None:
            current = DefaultApp(
                id=app_id,
                name=resolved.name or _display_name(desktop_id or command),
                desktop_id=resolved.desktop_id,
                command=resolved.command or command,
                config_paths=find_config_paths(paths, resolved),
            )
            found[app_id] = current
        if role not in current.roles:
            current.roles.append(role)
        if not current.config_paths:
            current.config_paths = find_config_paths(paths, resolved)
    return list(found.values())


def default_terminal_command(paths: Paths) -> str:
    for role, desktop_id, command in _iter_configured_defaults(paths):
        if role != "Terminal emulator":
            continue
        resolved = resolve_app(paths, desktop_id or command)
        return resolved.command or command or desktop_id
    return ""


def resolve_app(paths: Paths, value: str) -> DesktopApp:
    text = value.strip()
    if not text:
        return DesktopApp(desktop_id="", name="", command="")
    desktop_id = text if text.endswith(".desktop") else ""
    command = "" if desktop_id else Path(text).name
    desktop_file = find_desktop_file(paths, desktop_id or f"{command}.desktop")
    if desktop_file is None and desktop_id:
        desktop_file = find_desktop_file(paths, desktop_id)
    name = ""
    flatpak_id = ""
    if desktop_file is not None:
        parsed = parse_desktop_file(desktop_file)
        name = parsed.get("Name") or ""
        exec_line = parsed.get("Exec") or parsed.get("TryExec") or ""
        command = command_from_exec(exec_line) or command
        flatpak_id = flatpak_id_from_exec(exec_line)
        desktop_id = desktop_file.name
    if not name:
        name = _display_name(desktop_id or command or text)
    if not desktop_id and command:
        guessed = find_desktop_file(paths, f"{command}.desktop")
        if guessed is not None:
            desktop_id = guessed.name
            desktop_file = guessed
    return DesktopApp(
        desktop_id=desktop_id,
        name=name,
        command=command,
        desktop_file=desktop_file,
        flatpak_id=flatpak_id,
    )


def find_config_paths(paths: Paths, app: DesktopApp) -> list[Path]:
    tokens = _identity_tokens(app)
    found: list[Path] = []
    seen: set[Path] = set()

    def add(path: Path) -> None:
        try:
            resolved = path.resolve()
        except OSError:
            resolved = path
        if resolved in seen or not path.exists():
            return
        if path.name in SKIP_CONFIG_NAMES or path.name == "applications":
            return
        if path.suffix == ".desktop" or "reporting" in path.name.lower():
            return
        seen.add(resolved)
        found.append(path)

    if app.flatpak_id:
        flatpak_root = paths.home / ".var" / "app" / app.flatpak_id
        add(flatpak_root / "config")
        add(flatpak_root / "data")

    for token in tokens:
        for candidate in (
            paths.config_home / token,
            paths.config_home / f"{token}rc",
            paths.config_home / f"{token}.conf",
            paths.state_home / token,
            paths.data_home / token,
            paths.home / f".{token}",
            paths.home / f".{token}rc",
        ):
            add(candidate)

    for root in (paths.config_home, paths.state_home, paths.data_home):
        if not root.is_dir():
            continue
        try:
            children = list(root.iterdir())
        except OSError:
            continue
        for child in children:
            if child.name == "applications":
                continue
            if _matches_tokens(child.name, tokens):
                add(child)
    return found


def find_desktop_file(paths: Paths, desktop_id: str) -> Path | None:
    name = desktop_id if desktop_id.endswith(".desktop") else f"{desktop_id}.desktop"
    search = [
        paths.data_home / "applications" / name,
        paths.data_home / "flatpak" / "exports" / "share" / "applications" / name,
        Path("/usr/local/share/applications") / name,
        Path("/usr/share/applications") / name,
        Path("/var/lib/flatpak/exports/share/applications") / name,
    ]
    extra = os.environ.get("XDG_DATA_DIRS", "")
    if extra and paths.home == Path.home():
        for folder in extra.split(":"):
            if folder:
                search.append(Path(folder) / "applications" / name)
    aliases = [name]
    stem = name[: -len(".desktop")] if name.endswith(".desktop") else name
    if stem.endswith("-stable"):
        aliases.append(stem[: -len("-stable")] + ".desktop")
    folders = [candidate.parent for candidate in search]
    seen_folders: list[Path] = []
    for folder in folders:
        if folder not in seen_folders:
            seen_folders.append(folder)
    for alias in aliases:
        for folder in seen_folders:
            candidate = folder / alias
            if candidate.is_file():
                return candidate
    return None


def parse_desktop_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    in_entry = False
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return values
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("[") and line.endswith("]"):
            in_entry = line == "[Desktop Entry]"
            continue
        if not in_entry or not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key in {"Name", "Exec", "TryExec"} and key not in values:
            values[key] = value.strip()
    return values


def command_from_exec(exec_line: str) -> str:
    cleaned = DESKTOP_FIELD.sub("", exec_line).strip()
    if not cleaned:
        return ""
    try:
        parts = shlex.split(cleaned)
    except ValueError:
        parts = cleaned.split()
    while parts and (parts[0] == "env" or ENV_ASSIGNMENT.match(parts[0])):
        parts.pop(0)
    if not parts:
        return ""
    if Path(parts[0]).name == "flatpak":
        return ""
    return Path(parts[0]).name


def flatpak_id_from_exec(exec_line: str) -> str:
    cleaned = DESKTOP_FIELD.sub("", exec_line).strip()
    try:
        parts = shlex.split(cleaned)
    except ValueError:
        parts = cleaned.split()
    if len(parts) >= 3 and Path(parts[0]).name == "flatpak" and parts[1] == "run":
        for part in parts[2:]:
            if not part.startswith("-"):
                return part
    return ""


def mimeapps_files(paths: Paths) -> list[Path]:
    names = ["mimeapps.list"]
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "")
    if paths.home == Path.home() and desktop:
        for part in desktop.split(":"):
            slug = part.strip().lower()
            if slug:
                names.append(f"{slug}-mimeapps.list")
    else:
        names.append("kineticwe-mimeapps.list")
    found: list[Path] = []
    for name in names:
        for candidate in (
            paths.config_home / name,
            paths.data_home / "applications" / name,
        ):
            if candidate.is_file() and candidate not in found:
                found.append(candidate)
    return found


def kdeglobals_files(paths: Paths) -> list[Path]:
    found: list[Path] = []
    for candidate in (paths.kdeglobals, paths.kinetic / "kdeglobals"):
        if candidate.is_file() and candidate.resolve() not in {item.resolve() for item in found}:
            found.append(candidate)
    return found


def parse_mimeapps(path: Path) -> dict[str, str]:
    defaults: dict[str, str] = {}
    try:
        document = parse_ini(path.read_text(encoding="utf-8"))
    except OSError:
        return defaults
    section = document.section("Default Applications")
    if section is None:
        return defaults
    for key, value in section.entries:
        desktop_id = value.split(";", 1)[0].strip()
        if desktop_id:
            defaults[key] = desktop_id
    return defaults


def parse_kde_defaults(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        document = parse_ini(path.read_text(encoding="utf-8"))
    except OSError:
        return values
    section = document.section("General")
    if section is None:
        return values
    for key in ("TerminalApplication", "TerminalService", "BrowserApplication"):
        value = section.get(key)
        if value:
            values[key] = value.strip()
    return values


def _iter_configured_defaults(paths: Paths) -> list[tuple[str, str, str]]:
    entries: list[tuple[str, str, str]] = []
    seen: set[tuple[str, str, str]] = set()

    def add(role: str, desktop_id: str = "", command: str = "") -> None:
        desktop_id = desktop_id.strip()
        command = command.strip()
        if not desktop_id and not command:
            return
        item = (role, desktop_id, command)
        if item in seen:
            return
        seen.add(item)
        entries.append(item)

    for kdeglobals in kdeglobals_files(paths):
        values = parse_kde_defaults(kdeglobals)
        terminal = values.get("TerminalService") or values.get("TerminalApplication") or ""
        if terminal.endswith(".desktop"):
            add("Terminal emulator", desktop_id=terminal)
        elif terminal:
            add("Terminal emulator", command=terminal)
        browser = values.get("BrowserApplication") or ""
        if browser.endswith(".desktop"):
            add("Web browser", desktop_id=browser)
        elif browser:
            add("Web browser", command=browser)

    mime_defaults: dict[str, str] = {}
    for mimeapps in mimeapps_files(paths):
        for key, desktop_id in parse_mimeapps(mimeapps).items():
            mime_defaults.setdefault(key, desktop_id)

    claimed: set[str] = set()
    for role, mime_types in DEFAULT_APP_ROLES:
        for mime_type in mime_types:
            desktop_id = mime_defaults.get(mime_type)
            if desktop_id:
                add(role, desktop_id=desktop_id)
                claimed.add(mime_type)

    for mime_type, desktop_id in mime_defaults.items():
        if mime_type not in claimed:
            add("Default app", desktop_id=desktop_id)
    return entries


def _identity_tokens(app: DesktopApp) -> list[str]:
    raw: list[str] = []
    if app.command:
        raw.append(app.command)
    if app.desktop_id:
        stem = app.desktop_id[:-8] if app.desktop_id.endswith(".desktop") else app.desktop_id
        raw.append(stem)
        raw.extend(stem.replace("_", "-").split("."))
        raw.extend(stem.split("-"))
    if app.name:
        raw.append(app.name.replace(" ", ""))
        raw.extend(app.name.split())
    if app.flatpak_id:
        raw.append(app.flatpak_id)
        raw.extend(app.flatpak_id.split("."))
    tokens: list[str] = []
    for item in raw:
        token = item.strip()
        if len(token) < 3:
            continue
        lowered = token.lower()
        if lowered in GENERIC_TOKENS:
            continue
        if token not in tokens:
            tokens.append(token)
        if lowered not in tokens:
            tokens.append(lowered)
    return tokens


def _matches_tokens(name: str, tokens: list[str]) -> bool:
    lowered = name.lower()
    if lowered in SKIP_CONFIG_NAMES:
        return False
    for token in tokens:
        needle = token.lower()
        if lowered == needle or lowered.startswith(needle):
            return True
        if len(needle) >= 4 and needle in lowered:
            return True
    return False


def _app_id(resolved: DesktopApp, desktop_id: str, command: str) -> str:
    if resolved.desktop_id:
        return resolved.desktop_id
    if desktop_id:
        return desktop_id if desktop_id.endswith(".desktop") else f"{desktop_id}.desktop"
    if resolved.command:
        return resolved.command
    return command or "app"


def _display_name(value: str) -> str:
    text = value.strip()
    if text.endswith(".desktop"):
        text = text[: -len(".desktop")]
    text = text.split(".")[-1]
    pretty = text.replace("-", " ").replace("_", " ").strip()
    return pretty.title() if pretty else value
