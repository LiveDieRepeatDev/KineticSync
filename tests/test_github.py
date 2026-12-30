from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from kineticsync.github import GitHubError, normalize_repo, select_repo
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


if __name__ == "__main__":
    unittest.main()
