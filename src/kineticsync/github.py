"""GitHub and git helpers for the private settings repository."""

from __future__ import annotations

import os
import pty
import re
import shutil
import subprocess
from pathlib import Path

from kineticsync.paths import Paths
from kineticsync.toml_io import load_toml, write_toml

DEFAULT_REPO_NAME = "kineticsync-settings"
REPO_PART = re.compile(r"^[A-Za-z0-9._-]+$")
DEVICE_CODE = re.compile(r"\b([A-Z0-9]{4}-[A-Z0-9]{4})\b")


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
    data = load_toml(paths.config_file)
    repo = str(data.get("repo") or "")
    return {"repo": repo}


def save_config(paths: Paths, repo: str) -> None:
    paths.config_dir.mkdir(parents=True, exist_ok=True)
    write_toml(paths.config_file, {"repo": repo})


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


def start_login() -> None:
    if not shutil.which("gh"):
        raise GitHubError("gh is not installed")
    subprocess.Popen(
        [
            "gh",
            "auth",
            "login",
            "--hostname",
            "github.com",
            "--git-protocol",
            "https",
            "--web",
            "--clipboard=false",
        ],
        start_new_session=True,
    )


class LoginSession:
    """Drive `gh auth login` and expose the one-time browser code."""

    def __init__(self) -> None:
        self.output = ""
        self.code = ""
        self._entered = False
        self._master = -1
        self._proc: subprocess.Popen[bytes] | None = None

    def start(self) -> None:
        if not shutil.which("gh"):
            raise GitHubError("gh is not installed")
        master, slave = pty.openpty()
        self._master = master
        self._proc = subprocess.Popen(
            [
                "gh",
                "auth",
                "login",
                "--hostname",
                "github.com",
                "--git-protocol",
                "https",
                "--web",
                "--clipboard=false",
            ],
            stdin=slave,
            stdout=slave,
            stderr=slave,
            close_fds=True,
        )
        os.close(slave)
        os.set_blocking(master, False)

    def poll(self) -> str:
        if self._master < 0:
            return self.output
        try:
            chunk = os.read(self._master, 4096)
        except BlockingIOError:
            chunk = b""
        except OSError:
            chunk = b""
        if chunk:
            self.output += chunk.decode("utf-8", errors="replace")
            match = DEVICE_CODE.search(self.output)
            if match:
                self.code = match.group(1)
            lowered = self.output.lower()
            if not self._entered and (
                "press enter" in lowered
                or "one-time code" in lowered
                or "authenticate git" in lowered
            ):
                self.send("\n")
                self._entered = True
            if "re-authenticate" in lowered and "y/n" in lowered:
                self.send("y\n")
        return self.output

    def send(self, text: str) -> None:
        if self._master >= 0:
            os.write(self._master, text.encode("utf-8"))

    def finished(self) -> bool:
        return self._proc is not None and self._proc.poll() is not None

    def returncode(self) -> int | None:
        if self._proc is None:
            return None
        return self._proc.poll()

    def close(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            self._proc.terminate()
        if self._master >= 0:
            os.close(self._master)
            self._master = -1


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
