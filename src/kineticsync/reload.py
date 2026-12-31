"""Reload Noctalia and reapply KineticWE keybinds after a restore."""

from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path

from kineticsync.paths import Paths
from kineticsync.toml_io import load_toml

NOCTALIA = Path("/usr/bin/noctalia-kwe")


KEYBIND_FILES = {
    "keybinds.kwe",
    "custom-keybinds.kwe",
    "kglobalshortcutsrc",
    "kglobalaccelrc",
}


def reload_desktop(
    *,
    noctalia: bool = True,
    keybinds: bool = True,
) -> list[str]:
    messages: list[str] = []
    commands: list[tuple[list[str], str]] = []
    if noctalia:
        commands.append((["msg", "config-reload"], "Reloaded Noctalia settings"))
    if keybinds:
        commands.append((["msg", "keybinds-import"], "Reapplied KineticWE keybinds"))
    if not commands:
        return messages
    binary = str(NOCTALIA) if NOCTALIA.is_file() else shutil.which("noctalia-kwe")
    if not binary:
        return ["Noctalia is not installed; skipped reload."]
    for command, label in commands:
        result = _run_msg(binary, command)
        if result.returncode != 0:
            time.sleep(1)
            result = _run_msg(binary, command)
        if result.returncode == 0:
            messages.append(label)
        else:
            detail = (result.stderr or result.stdout).strip() or "not running"
            messages.append(f"{label} skipped: {detail}")
    return messages


def reload_after_restore(paths: Paths, changed: list[str]) -> list[str]:
    noctalia = False
    keybinds = False
    settings = _resolved(paths.noctalia_settings)
    kinetic = _resolved(paths.kinetic)
    watched = _noctalia_watch_roots(paths)
    for item in changed:
        resolved = _resolved(Path(item))
        if resolved == settings or _under_any(resolved, watched):
            noctalia = True
            continue
        if resolved.parent == kinetic and resolved.name in KEYBIND_FILES:
            keybinds = True
    return reload_desktop(noctalia=noctalia, keybinds=keybinds)


def _noctalia_watch_roots(paths: Paths) -> list[Path]:
    roots: list[Path] = []
    settings = load_toml(paths.noctalia_settings)
    plugins = settings.get("plugins")
    sources = plugins.get("source") if isinstance(plugins, dict) else None
    if isinstance(sources, list):
        for source in sources:
            if isinstance(source, dict) and source.get("kind") == "path":
                location = str(source.get("location") or "")
                if location:
                    roots.append(_resolved(paths.expand(location)))
    shell = settings.get("shell")
    avatar = shell.get("avatar_path") if isinstance(shell, dict) else None
    if isinstance(avatar, str) and avatar:
        roots.append(_resolved(paths.expand(avatar)))
    return roots


def _under_any(path: Path, roots: list[Path]) -> bool:
    for root in roots:
        if path == root:
            return True
        try:
            path.relative_to(root)
            return True
        except ValueError:
            continue
    return False


def _resolved(path: Path) -> Path:
    try:
        return path.resolve()
    except OSError:
        return path


def _run_msg(binary: str, command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [binary, *command],
        check=False,
        text=True,
        capture_output=True,
    )
