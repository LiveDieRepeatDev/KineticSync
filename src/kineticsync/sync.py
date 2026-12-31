"""Backup, restore, and conflict-aware sync for KineticSync."""

from __future__ import annotations

import json
import shutil
import socket
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from kineticsync.github import (
    GitHubError,
    commit_and_push,
    ensure_settings_repo,
    fetch_repo,
    local_head,
    remote_head,
    repo_has_snapshot,
)
from kineticsync.merge import apply_snapshot
from kineticsync.paths import Paths
from kineticsync.reload import reload_after_restore
from kineticsync.snapshot import export_snapshot, live_snapshot_hash, snapshot_hash


class SyncConflict(RuntimeError):
    pass


@dataclass
class SyncResult:
    action: str
    message: str
    changed: list[str]


def load_state(paths: Paths) -> dict[str, str]:
    if not paths.state_file.is_file():
        return {}
    data = json.loads(paths.state_file.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def save_state(paths: Paths, commit: str, snapshot: str) -> None:
    paths.state_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "last_sync_commit": commit,
        "last_snapshot_hash": snapshot,
        "last_sync_at": datetime.now(timezone.utc).isoformat(),
        "hostname": socket.gethostname(),
    }
    paths.state_file.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def status_text(paths: Paths | None = None) -> str:
    paths = paths or Paths.default()
    state = load_state(paths)
    lines = [
        f"local clone: {paths.repo_dir}",
        f"last sync: {state.get('last_sync_at') or 'never'}",
        f"last commit: {state.get('last_sync_commit') or 'none'}",
    ]
    return "\n".join(lines)


def backup(paths: Paths | None = None, force: bool = False) -> SyncResult:
    paths = paths or Paths.default()
    repo = ensure_settings_repo(paths)
    fetch_repo(paths)
    decision = compare(paths)
    if decision == "conflict" and not force:
        raise SyncConflict("This machine and GitHub both changed. Choose which side to keep.")
    if decision == "remote-ahead" and not force:
        raise SyncConflict("GitHub has newer settings. Restore first, or back up this machine to replace them.")

    export_snapshot(paths, paths.repo_dir)
    _write_repo_readme(paths.repo_dir)
    commit = commit_and_push(
        paths,
        f"Backup settings from {socket.gethostname()}",
        force_with_lease=force and decision in {"conflict", "remote-ahead"},
    )
    digest = snapshot_hash(paths.repo_dir)
    save_state(paths, commit, digest)
    return SyncResult("backup", f"Backed up settings to {repo}.", [])


def restore(paths: Paths | None = None, force: bool = False) -> SyncResult:
    paths = paths or Paths.default()
    ensure_settings_repo(paths)
    fetch_repo(paths)
    if not repo_has_snapshot(paths):
        raise GitHubError("The GitHub settings repository does not have a backup yet.")
    decision = compare(paths)
    if decision == "conflict" and not force:
        raise SyncConflict("This machine and GitHub both changed. Choose which side to keep.")
    if decision == "local-ahead" and not force:
        raise SyncConflict("This machine has newer settings. Back up first, or restore GitHub to replace them.")

    backup_live_files(paths)
    changed = apply_snapshot(paths, paths.repo_dir)
    reload_messages = reload_after_restore(paths, changed)
    commit = remote_head(paths) or local_head(paths.repo_dir)
    save_state(paths, commit, snapshot_hash(paths.repo_dir))
    detail = "Restored settings from GitHub."
    if reload_messages:
        detail += " " + " ".join(reload_messages)
    return SyncResult("restore", detail, changed)


def sync(paths: Paths | None = None, keep: str | None = None) -> SyncResult:
    paths = paths or Paths.default()
    ensure_settings_repo(paths)
    fetch_repo(paths)
    if not repo_has_snapshot(paths):
        return backup(paths, force=True)

    decision = compare(paths)
    if keep == "local":
        return backup(paths, force=True)
    if keep == "remote":
        return restore(paths, force=True)
    if decision == "up-to-date":
        return SyncResult("sync", "Already up to date.", [])
    if decision == "local-ahead":
        return backup(paths, force=True)
    if decision == "remote-ahead":
        return restore(paths, force=True)
    raise SyncConflict("This machine and GitHub both changed. Choose which side to keep.")


def compare(paths: Paths) -> str:
    state = load_state(paths)
    local_hash = live_snapshot_hash(paths)
    remote_commit = remote_head(paths) or local_head(paths.repo_dir)
    last_commit = str(state.get("last_sync_commit") or "")
    last_hash = str(state.get("last_snapshot_hash") or "")

    remote_snapshot = snapshot_hash(paths.repo_dir) if repo_has_snapshot(paths) else ""
    local_changed = bool(last_hash) and local_hash != last_hash
    remote_changed = bool(last_commit) and remote_commit != last_commit

    if not last_commit and not last_hash:
        if not repo_has_snapshot(paths):
            return "local-ahead"
        if local_hash == remote_snapshot:
            return "up-to-date"
        return "conflict"

    if not local_changed and not remote_changed:
        return "up-to-date"
    if local_changed and not remote_changed:
        return "local-ahead"
    if remote_changed and not local_changed:
        return "remote-ahead"
    if local_hash == remote_snapshot:
        return "up-to-date"
    return "conflict"


def backup_live_files(paths: Paths) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = paths.backup_dir / stamp
    export_snapshot(paths, target)
    # Also keep the machine-local files that a restore must not lose track of.
    local_dir = target / "machine-local"
    local_dir.mkdir(parents=True, exist_ok=True)
    for name in ("kineticweoutputconfig.json", "kinetic-settings.kwe", "kineticwe.kwe", "kglobalshortcutsrc"):
        source = paths.kinetic / name
        if source.is_file():
            shutil.copy2(source, local_dir / name)
    if paths.noctalia_settings.is_file():
        shutil.copy2(paths.noctalia_settings, local_dir / "settings.toml")
    if paths.kdeglobals.is_file():
        shutil.copy2(paths.kdeglobals, local_dir / "kdeglobals")
    if paths.mimeapps.is_file():
        shutil.copy2(paths.mimeapps, local_dir / "mimeapps.list")
    return target


def _write_repo_readme(repo_dir: Path) -> None:
    readme = repo_dir / "README.md"
    readme.write_text(
        "# KineticSync settings\n\n"
        "Private KineticWE and Noctalia settings backup created by KineticSync.\n",
        encoding="utf-8",
    )
