"""Resolve the same Noctalia palette Kinetic Settings is using."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from kineticsync.palettes import BUILTIN_PALETTES
from kineticsync.paths import Paths
from kineticsync.toml_io import load_toml

ROLE_ALIASES = {
    "onprimary": "on_primary",
    "onsecondary": "on_secondary",
    "ontertiary": "on_tertiary",
    "onerror": "on_error",
    "onsurface": "on_surface",
    "onsurfacevariant": "on_surface_variant",
    "surfacevariant": "surface_container",
    "outline": "outline_variant",
    "onhover": "on_hover",
    "mprimary": "primary",
    "monprimary": "on_primary",
    "msecondary": "secondary",
    "monsecondary": "on_secondary",
    "mtertiary": "tertiary",
    "montertiary": "on_tertiary",
    "merror": "error",
    "monerror": "on_error",
    "msurface": "surface",
    "monsurface": "on_surface",
    "msurfacevariant": "surface_container",
    "monsurfacevariant": "on_surface_variant",
    "moutline": "outline_variant",
    "mhover": "hover",
    "monhover": "on_hover",
}


@dataclass(frozen=True)
class Palette:
    name: str
    source: str
    mode: str
    colors: dict[str, str]

    def color(self, role: str) -> str:
        return self.colors[role]


def noctalia_binary() -> str | None:
    packaged = Path("/usr/bin/noctalia-kwe")
    if packaged.is_file():
        return str(packaged)
    for name in ("noctalia-kwe", "noctalia"):
        found = shutil.which(name)
        if found:
            return found
    return None


def load_palette(paths: Paths | None = None, use_ipc: bool = True) -> Palette:
    paths = paths or Paths.default()
    binary = noctalia_binary() if use_ipc else None
    scheme_line = _ipc(binary, "color-scheme-get")
    mode = (_ipc(binary, "theme-mode-get") or "").strip().lower()
    theme = _theme_table(paths, binary)
    if not scheme_line:
        scheme_line = _scheme_from_theme(theme)
    source, _, name = scheme_line.strip().partition(" ")
    source = source or "builtin"
    name = name.strip()
    if mode not in {"dark", "light"}:
        configured = str(theme.get("mode") or "dark").strip().lower()
        mode = configured if configured in {"dark", "light"} else "dark"
    pure_black = bool(theme.get("pure_black_dark")) and mode == "dark"
    colors = _colors_for(paths, binary, theme, source, name, mode, pure_black)
    if pure_black:
        colors = _apply_pure_black(colors)
    return Palette(name=name or "Catppuccin", source=source, mode=mode, colors=colors)


def palette_from_roles(roles: dict[str, Any], mode: str = "dark") -> dict[str, str]:
    normalized = _normalize_roles(roles)
    surface = normalized.get("surface") or ("#1e1e2e" if mode == "dark" else "#eff1f5")
    container = normalized.get("surface_container") or _mix(surface, "#ffffff" if mode == "dark" else "#000000", 0.08)
    primary = normalized.get("primary") or ("#cba6f7" if mode == "dark" else "#8839ef")
    on_surface = normalized.get("on_surface") or _on_color(surface)
    on_primary = normalized.get("on_primary") or _on_color(primary)
    colors = {
        "primary": primary,
        "on_primary": on_primary,
        "secondary": normalized.get("secondary") or primary,
        "on_secondary": normalized.get("on_secondary") or _on_color(normalized.get("secondary") or primary),
        "tertiary": normalized.get("tertiary") or primary,
        "on_tertiary": normalized.get("on_tertiary") or _on_color(normalized.get("tertiary") or primary),
        "error": normalized.get("error") or "#f38ba8",
        "on_error": normalized.get("on_error") or _on_color(normalized.get("error") or "#f38ba8"),
        "surface": surface,
        "on_surface": on_surface,
        "on_surface_variant": normalized.get("on_surface_variant") or _mix(on_surface, surface, 0.38),
        "surface_container": container,
        "outline_variant": normalized.get("outline_variant") or _mix(container, on_surface, 0.22),
        "hover": normalized.get("hover") or primary,
        "on_hover": normalized.get("on_hover") or on_primary,
        "shadow": normalized.get("shadow") or "#000000",
    }
    colors["surface_container_low"] = normalized.get("surface_container_low") or _mix(surface, container, 0.45)
    colors["surface_container_high"] = normalized.get("surface_container_high") or _mix(container, on_surface, 0.08)
    colors["surface_container_highest"] = normalized.get("surface_container_highest") or _mix(
        container, on_surface, 0.14
    )
    return colors


def builtin_colors(name: str, mode: str, pure_black: bool = False) -> dict[str, str]:
    entry = BUILTIN_PALETTES.get(name) or BUILTIN_PALETTES["Catppuccin"]
    variant = entry.get(mode) or entry["dark"]
    colors = palette_from_roles(variant, mode)
    if pure_black and mode == "dark":
        colors = _apply_pure_black(colors)
    return colors


def _colors_for(
    paths: Paths,
    binary: str | None,
    theme: dict[str, Any],
    source: str,
    name: str,
    mode: str,
    pure_black: bool,
) -> dict[str, str]:
    if source == "community":
        found = _community_roles(paths, name, mode)
        if found:
            return palette_from_roles(found, mode)
    elif source == "custom":
        found = _custom_roles(paths, name, mode)
        if found:
            return palette_from_roles(found, mode)
    elif source == "wallpaper":
        generated = _wallpaper_roles(paths, binary, theme, mode, pure_black)
        if generated:
            return palette_from_roles(generated, mode)
    builtin_name = name if source == "builtin" and name in BUILTIN_PALETTES else "Catppuccin"
    return builtin_colors(builtin_name, mode)


def _theme_table(paths: Paths, binary: str | None) -> dict[str, Any]:
    text = _ipc(binary, "config-get", "theme")
    if text:
        try:
            import tomllib

            parsed = tomllib.loads(text)
        except Exception:  # noqa: BLE001
            parsed = {}
        if isinstance(parsed, dict):
            return parsed
    for path in (
        paths.noctalia_settings,
        paths.state_home / "noctalia" / "settings.toml",
        paths.config_home / "noctalia" / "settings.toml",
    ):
        theme = load_toml(path).get("theme")
        if isinstance(theme, dict) and theme:
            return theme
    return {}


def _scheme_from_theme(theme: dict[str, Any]) -> str:
    source = str(theme.get("source") or "builtin")
    if source == "community":
        return f"community {theme.get('community_palette') or ''}".strip()
    if source == "custom":
        return f"custom {theme.get('custom_palette') or ''}".strip()
    if source == "wallpaper":
        return f"wallpaper {theme.get('wallpaper_scheme') or 'm3-content'}"
    return f"builtin {theme.get('builtin') or 'Catppuccin'}"


def _community_roles(paths: Paths, name: str, mode: str) -> dict[str, Any] | None:
    for catalog in (
        paths.state_home / "noctalia-kwe" / "community-palettes" / ".catalog" / "palettes.json",
        paths.state_home / "noctalia" / "community-palettes" / ".catalog" / "palettes.json",
    ):
        entry = _catalog_entry(catalog, name)
        if entry is None:
            continue
        variant = entry.get(mode) or entry.get("dark") or {}
        if isinstance(variant, dict):
            return variant
    return None


def _custom_roles(paths: Paths, name: str, mode: str) -> dict[str, Any] | None:
    filename = f"{name}.json"
    candidates = [
        paths.config_home / "noctalia" / "palettes" / filename,
        paths.config_home / "noctalia-kwe" / "palettes" / filename,
        paths.state_home / "noctalia-kwe" / "palettes" / filename,
        paths.state_home / "noctalia" / "palettes" / filename,
        paths.config_home / "noctalia" / "palettes" / name / filename,
        paths.config_home / "noctalia" / "colorschemes" / name / filename,
    ]
    for path in candidates:
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        variant = data.get(mode) or data.get("dark") or data
        if isinstance(variant, dict):
            return variant
    return None


_wallpaper_cache: dict[tuple[Any, ...], dict[str, Any]] = {}


def _wallpaper_roles(
    paths: Paths,
    binary: str | None,
    theme: dict[str, Any],
    mode: str,
    pure_black: bool,
) -> dict[str, Any] | None:
    if not binary:
        return None
    image = _wallpaper_path(paths)
    if image is None:
        return None
    scheme = str(theme.get("wallpaper_scheme") or "m3-content")
    signature = (str(image), image.stat().st_mtime_ns, scheme, mode, pure_black)
    cached = _wallpaper_cache.get(signature)
    if cached is not None:
        return cached
    command = [binary, "theme", str(image), "--scheme", scheme, f"--{mode}"]
    if pure_black:
        command.append("--pure-black")
    try:
        result = subprocess.run(command, check=False, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0 or not result.stdout.strip():
        return None
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    _wallpaper_cache.clear()
    _wallpaper_cache[signature] = data
    return data


def _wallpaper_path(paths: Paths) -> Path | None:
    for settings in (
        paths.noctalia_settings,
        paths.state_home / "noctalia" / "settings.toml",
    ):
        data = load_toml(settings)
        wallpaper = data.get("wallpaper")
        if not isinstance(wallpaper, dict):
            continue
        for key in ("default", "last"):
            entry = wallpaper.get(key)
            if isinstance(entry, dict) and entry.get("path"):
                path = paths.expand(str(entry["path"]))
                if path.is_file():
                    return path
    return None


def _catalog_entry(path: Path, name: str) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, list):
        return None
    for item in data:
        if isinstance(item, dict) and str(item.get("name") or "") == name:
            return item
    return None


def _ipc(binary: str | None, *args: str) -> str:
    if not binary:
        return ""
    try:
        result = subprocess.run(
            [binary, "msg", *args],
            check=False,
            capture_output=True,
            text=True,
            timeout=3,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if result.returncode != 0:
        return ""
    return result.stdout.strip()


def _normalize_roles(roles: dict[str, Any]) -> dict[str, str]:
    normalized: dict[str, str] = {}
    for key, value in roles.items():
        if not isinstance(value, str) or not value.startswith("#"):
            continue
        token = "".join(ch for ch in key.lower() if ch.isalnum() or ch == "_")
        role = ROLE_ALIASES.get(token.replace("_", ""), None)
        if role is None:
            role = ROLE_ALIASES.get(token, token)
        normalized[role] = value.lower()
    return normalized


def _apply_pure_black(colors: dict[str, str]) -> dict[str, str]:
    updated = dict(colors)
    updated["surface"] = "#000000"
    for role in (
        "surface_container",
        "surface_container_low",
        "surface_container_high",
        "surface_container_highest",
    ):
        updated[role] = _mix(updated[role], "#000000", 0.45)
    return updated


def _on_color(background: str) -> str:
    return "#11111b" if _luminance(background) > 0.42 else "#f4f4f8"


def _luminance(value: str) -> float:
    red, green, blue = _rgb(value)

    def channel(component: int) -> float:
        scaled = component / 255
        if scaled <= 0.04045:
            return scaled / 12.92
        return ((scaled + 0.055) / 1.055) ** 2.4

    return 0.2126 * channel(red) + 0.7152 * channel(green) + 0.0722 * channel(blue)


def _mix(left: str, right: str, amount: float) -> str:
    first = _rgb(left)
    second = _rgb(right)
    mixed = [round(first[index] + (second[index] - first[index]) * amount) for index in range(3)]
    return "#{:02x}{:02x}{:02x}".format(*mixed)


def _rgb(value: str) -> tuple[int, int, int]:
    text = value.removeprefix("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)
