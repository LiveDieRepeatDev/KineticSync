"""GitHub and git helpers for the private settings repository."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from kineticsync.options import load_raw_config, save_raw_config
from kineticsync.paths import Paths

DEFAULT_REPO_NAME = "kineticsync-settings"
REPO_PART = re.compile(r"^[A-Za-z0-9._-]+$")
TERMINAL_CANDIDATES = (
    "kitty",
    "ghostty",
    "alacritty",
    "kgx",
    "gnome-terminal",
    "konsole",
    "xfce4-terminal",
    "foot",
    "wezterm",
    "xterm",
)
LOGIN_SCRIPT = """\
gh auth login
status=$?
printf '\\n'
if [ "$status" -eq 0 ]; then
  printf 'GitHub sign-in finished.\\n'
else
  printf 'GitHub sign-in did not finish.\\n'
fi
printf 'Press Enter to close this window.'
IFS= read -r _
exit "$status"
"""


class GitHubError(RuntimeError):
    pass


def gh_available() -> bool:
    return shutil.which("gh") is not None and shutil.which("git") is not None


def auth_status() -> dict[str, str | bool]:
    if not gh_available():
        return {"signed_in": False, "login": "", "detail": "gh and git are required"}
    result = _run(["gh", "auth", "status"], check=False)
    signed_in = result.returncode == 0
    login = current_login() if signed_in else ""
    detail = (result.stdout or result.stderr).strip()
    return {"signed_in": signed_in, "login": login, "detail": detail}


def current_login() -> str:
    result = _run(["gh", "api", "user", "--jq", ".login"], check=False)
    if result.returncode != 0:
        return ""
    return result.stdout.strip()


def load_config(paths: Paths) -> dict[str, str]:
    data = load_raw_config(paths)
    repo = str(data.get("repo") or "")
    return {"repo": repo}


def save_config(paths: Paths, repo: str) -> None:
    data = load_raw_config(paths)
    data["repo"] = repo
    save_raw_config(paths, data)


def normalize_repo(value: str, login: str) -> str:
    text = value.strip()
    if text.endswith(".git"):
        text = text[:-4]
    prefix = "https://github.com/"
    if text.startswith(prefix):
        text = text[len(prefix) :]
    text = text.strip("/")
    if not text:
        raise GitHubError("Enter a repository name.")
    if "/" in text:
        owner, name = text.split("/", 1)
    else:
        if not login:
            raise GitHubError("Sign in with GitHub before choosing a repository name.")
        owner, name = login, text
    if "/" in name or not REPO_PART.match(owner) or not REPO_PART.match(name):
        raise GitHubError("Use a repository name such as kineticsync-settings.")
    return f"{owner}/{name}"


def suggested_repo_name(paths: Paths) -> str:
    configured = load_config(paths)["repo"]
    if configured:
        return configured.split("/", 1)[-1]
    return DEFAULT_REPO_NAME


def select_repo(paths: Paths, value: str) -> str:
    login = current_login()
    repo = normalize_repo(value, login)
    previous = load_config(paths)["repo"]
    save_config(paths, repo)
    if previous != repo:
        _drop_local_clone(paths)
        if paths.state_file.exists():
            paths.state_file.unlink()
    return repo


def default_repo(paths: Paths) -> str:
    configured = load_config(paths)["repo"]
    if configured:
        return configured
    raise GitHubError("Choose a settings repository name before syncing.")


def ensure_settings_repo(paths: Paths) -> str:
    if not auth_status()["signed_in"]:
        raise GitHubError("GitHub is not signed in. Sign in from KineticSync, then try again.")
    repo = default_repo(paths)
    save_config(paths, repo)
    if not _repo_exists(repo):
        created = _run(
            [
                "gh",
                "repo",
                "create",
                repo,
                "--private",
                "--description",
                "Private KineticSync settings backup",
            ],
            check=False,
        )
        if created.returncode != 0:
            raise GitHubError((created.stderr or created.stdout).strip() or f"could not create {repo}")
    _ensure_clone(paths, repo)
    return repo


def fetch_repo(paths: Paths) -> None:
    repo_dir = paths.repo_dir
    if not (repo_dir / ".git").is_dir():
        raise GitHubError("settings repository is not cloned yet")
    fetched = _run(["git", "-C", str(repo_dir), "fetch", "origin"], check=False)
    if fetched.returncode != 0 and not _remote_head(repo_dir):
        # An empty GitHub repo has no branch yet; that is fine on first backup.
        return
    if fetched.returncode != 0:
        raise GitHubError((fetched.stderr or fetched.stdout).strip() or "git fetch failed")
    if _remote_head(repo_dir):
        _run(["git", "-C", str(repo_dir), "checkout", "-B", "main"], check=True)
        _run(["git", "-C", str(repo_dir), "reset", "--hard", "origin/main"], check=True)


def commit_and_push(paths: Paths, message: str, force_with_lease: bool = False) -> str:
    repo_dir = paths.repo_dir
    _run(["git", "-C", str(repo_dir), "add", "-A"], check=True)
    status = _run(["git", "-C", str(repo_dir), "status", "--porcelain"], check=True)
    if status.stdout.strip():
        commit = _run(["git", "-C", str(repo_dir), "commit", "-m", message], check=False)
        if commit.returncode != 0:
            raise GitHubError((commit.stderr or commit.stdout).strip() or "git commit failed")
    push_args = ["git", "-C", str(repo_dir), "push", "-u", "origin", "HEAD:main"]
    if force_with_lease:
        push_args.insert(-2, "--force-with-lease")
    pushed = _run(push_args, check=False)
    if pushed.returncode != 0:
        raise GitHubError((pushed.stderr or pushed.stdout).strip() or "git push failed")
    return local_head(repo_dir)


def local_head(repo_dir: Path) -> str:
    result = _run(["git", "-C", str(repo_dir), "rev-parse", "HEAD"], check=False)
    if result.returncode != 0:
        return ""
    return result.stdout.strip()


def remote_head(paths: Paths) -> str:
    return _remote_head(paths.repo_dir)


def find_terminal() -> str:
    names: list[str] = []
    configured = os.environ.get("TERMINAL", "").strip()
    if configured:
        names.append(configured)
    try:
        from kineticsync.apps import default_terminal_command

        user_terminal = default_terminal_command(Paths.default())
        if user_terminal:
            names.append(user_terminal)
    except Exception:  # noqa: BLE001
        pass
    names.extend(TERMINAL_CANDIDATES)
    seen: set[str] = set()
    for name in names:
        if name in seen:
            continue
        seen.add(name)
        found = shutil.which(name)
        if found:
            return found
    raise GitHubError("No terminal found. Run gh auth login in a terminal.")


def login_terminal_command(terminal: str | None = None) -> list[str]:
    terminal = terminal or find_terminal()
    name = Path(terminal).name
    runner = ["sh", "-c", LOGIN_SCRIPT]
    title = "KineticSync GitHub sign-in"
    if name == "kitty":
        return [terminal, "--title", title, *runner]
    if name == "ghostty":
        return [terminal, f"--title={title}", "-e", *runner]
    if name == "alacritty":
        return [terminal, "--title", title, "-e", *runner]
    if name == "kgx":
        return [terminal, "--title", title, "-e", *runner]
    if name == "gnome-terminal":
        return [terminal, f"--title={title}", "--", *runner]
    if name == "konsole":
        return [terminal, "--title", title, "-e", *runner]
    if name == "xfce4-terminal":
        return [terminal, "--title", title, "-e", "sh -c " + sh_quote(LOGIN_SCRIPT)]
    if name == "foot":
        return [terminal, f"--title={title}", *runner]
    if name == "wezterm":
        return [terminal, "start", "--", *runner]
    if name == "xterm":
        return [terminal, "-title", title, "-e", *runner]
    return [terminal, "-e", *runner]


def sh_quote(value: str) -> str:
    return "'" + value.replace("'", "'\"'\"'") + "'"


def launch_login_terminal() -> subprocess.Popen[bytes]:
    if not shutil.which("gh"):
        raise GitHubError("gh is not installed")
    return subprocess.Popen(login_terminal_command(), start_new_session=True)


def run_login() -> int:
    if not shutil.which("gh"):
        raise GitHubError("gh is not installed")
    if sys.stdin.isatty() and sys.stdout.isatty():
        return subprocess.call(["gh", "auth", "login"])
    process = launch_login_terminal()
    return process.wait()


def _drop_local_clone(paths: Paths) -> None:
    if paths.repo_dir.exists():
        shutil.rmtree(paths.repo_dir)


def _ensure_clone(paths: Paths, repo: str) -> None:
    repo_dir = paths.repo_dir
    if (repo_dir / ".git").is_dir():
        remote = _run(["git", "-C", str(repo_dir), "remote", "get-url", "origin"], check=False)
        if repo in (remote.stdout or ""):
            return
        _drop_local_clone(paths)
    repo_dir.parent.mkdir(parents=True, exist_ok=True)
    if repo_dir.exists():
        shutil.rmtree(repo_dir)
    cloned = _run(["gh", "repo", "clone", repo, str(repo_dir)], check=False)
    if cloned.returncode != 0:
        # Empty private repos can fail a normal clone; initialize locally and set the remote.
        repo_dir.mkdir(parents=True, exist_ok=True)
        _run(["git", "-C", str(repo_dir), "init", "-b", "main"], check=True)
        url = f"https://github.com/{repo}.git"
        _run(["git", "-C", str(repo_dir), "remote", "add", "origin", url], check=True)
        readme = repo_dir / "README.md"
        if not readme.exists():
            readme.write_text("# KineticSync settings\n\nPrivate settings backup created by KineticSync.\n", encoding="utf-8")


def _repo_exists(repo: str) -> bool:
    result = _run(["gh", "repo", "view", repo, "--json", "name"], check=False)
    return result.returncode == 0


def _remote_head(repo_dir: Path) -> str:
    result = _run(["git", "-C", str(repo_dir), "rev-parse", "origin/main"], check=False)
    if result.returncode != 0:
        return ""
    return result.stdout.strip()


def _run(command: list[str], check: bool) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(command, check=False, text=True, capture_output=True)
    if check and result.returncode != 0:
        raise GitHubError((result.stderr or result.stdout).strip() or " ".join(command))
    return result


def repo_has_snapshot(paths: Paths) -> bool:
    return (paths.repo_dir / "manifest.json").is_file()
