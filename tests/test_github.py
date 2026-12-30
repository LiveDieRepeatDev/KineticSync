from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from kineticsync.github import (
    GitHubError,
    find_terminal,
    login_terminal_command,
    normalize_repo,
    save_config,
    select_repo,
)
from kineticsync.paths import Paths


class GitHubNameTests(unittest.TestCase):
    def test_plain_name_uses_signed_in_account(self) -> None:
        self.assertEqual(
            normalize_repo("my-settings", "LiveDieRepeatDev"),
            "LiveDieRepeatDev/my-settings",
        )

    def test_owner_and_url_are_accepted(self) -> None:
        self.assertEqual(
            normalize_repo("LiveDieRepeatDev/kineticsync-settings", "other"),
            "LiveDieRepeatDev/kineticsync-settings",
        )
        self.assertEqual(
            normalize_repo("https://github.com/LiveDieRepeatDev/kineticsync-settings.git", "other"),
            "LiveDieRepeatDev/kineticsync-settings",
        )

    def test_invalid_name_is_rejected(self) -> None:
        with self.assertRaises(GitHubError):
            normalize_repo("not a repo", "LiveDieRepeatDev")

    def test_select_repo_saves_config(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            paths = Paths(home=Path(temp))
            repo = select_repo(paths, "desk-settings")
            self.assertTrue(repo.endswith("/desk-settings"))
            self.assertEqual(paths.config_file.read_text(encoding="utf-8").count(repo), 1)
            save_config(paths, repo)
            self.assertIn("repo", paths.config_file.read_text(encoding="utf-8"))


class LoginTerminalTests(unittest.TestCase):
    def test_kitty_command_runs_gh_auth_login(self) -> None:
        command = login_terminal_command("/usr/bin/kitty")
        self.assertEqual(command[0], "/usr/bin/kitty")
        self.assertIn("KineticSync GitHub sign-in", command)
        self.assertEqual(command[-3:-1], ["sh", "-c"])
        self.assertIn("gh auth login", command[-1])

    def test_ghostty_command_uses_execute_flag(self) -> None:
        command = login_terminal_command("/usr/bin/ghostty")
        self.assertEqual(command[:3], ["/usr/bin/ghostty", "--title=KineticSync GitHub sign-in", "-e"])
        self.assertIn("gh auth login", command[-1])

    def test_find_terminal_prefers_configured_terminal(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            terminal = Path(temp) / "myterm"
            terminal.write_text("#!/bin/sh\n", encoding="utf-8")
            terminal.chmod(0o755)
            with patch.dict(os.environ, {"TERMINAL": str(terminal), "PATH": temp}, clear=False):
                self.assertEqual(find_terminal(), str(terminal))

    def test_find_terminal_errors_when_none_exist(self) -> None:
        with patch.dict(os.environ, {"PATH": "/no/such/kineticsync-terminals"}, clear=False):
            os.environ.pop("TERMINAL", None)
            with self.assertRaises(GitHubError):
                find_terminal()


if __name__ == "__main__":
    unittest.main()
