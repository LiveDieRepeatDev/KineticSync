"""Reload Noctalia and reapply KineticWE keybinds after a restore."""

from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path

NOCTALIA = Path("/usr/bin/noctalia-kwe")


def reload_desktop() -> list[str]:
    messages: list[str] = []
    binary = str(NOCTALIA) if NOCTALIA.is_file() else shutil.which("noctalia-kwe")
    if not binary:
        return ["Noctalia is not installed; skipped reload."]
    for command, label in (
        (["msg", "config-reload"], "Reloaded Noctalia settings"),
        (["msg", "keybinds-import"], "Reapplied KineticWE keybinds"),
    ):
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


def _run_msg(binary: str, command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [binary, *command],
        check=False,
        text=True,
        capture_output=True,
    )
