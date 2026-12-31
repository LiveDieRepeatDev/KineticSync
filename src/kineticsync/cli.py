"""Command-line interface for KineticSync."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys

from kineticsync import __version__
from kineticsync import systemd as systemd_units
from kineticsync.apps import discover_default_apps
from kineticsync.github import auth_status, load_config, run_login, select_repo
from kineticsync.options import load_options, save_interval
from kineticsync.paths import Paths
from kineticsync.sync import SyncConflict, backup, restore, status_text, sync


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kineticsync",
        description=(
            "Back up KineticWE and Noctalia settings to GitHub and sync them "
            "across machines."
        ),
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("backup", help="back up this machine to GitHub")
    sub.add_parser("restore", help="restore settings from GitHub")

    sync_parser = sub.add_parser("sync", help="sync with GitHub")
    sync_parser.add_argument(
        "--auto",
        action="store_true",
        help="used by automatic sync; notify and stop if both sides changed",
    )
    sync_parser.add_argument(
        "--keep-local",
        action="store_true",
        help="resolve a conflict by keeping this machine",
    )
    sync_parser.add_argument(
        "--use-remote",
        action="store_true",
        help="resolve a conflict by using GitHub",
    )

    sub.add_parser("enable", help="install and start automatic sync")
    sub.add_parser("pause", help="pause automatic sync without removing it")
    sub.add_parser("disable", help="stop and remove automatic sync")
    sub.add_parser("status", help="show sync status")
    sub.add_parser("login", help="sign in to GitHub")
    repo_parser = sub.add_parser("repo", help="show or set the settings repository name")
    repo_parser.add_argument("name", nargs="?", help="repository name, or owner/name")
    interval_parser = sub.add_parser("interval", help="show or set how often automatic sync runs")
    interval_parser.add_argument("--days", type=int, help="days between automatic syncs")
    interval_parser.add_argument("--hours", type=int, help="hours between automatic syncs")
    sub.add_parser("gui", help="open the graphical interface")
    sub.add_parser("applet", help="show the tray applet")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    command = args.command

    if command is None:
        command = "gui"
        systemd_units.start_applet()

    try:
        if command == "gui":
            from kineticsync.gui import run_gui

            systemd_units.start_applet()
            return run_gui()
        if command == "applet":
            from kineticsync.applet import run_applet

            return run_applet()
        if command == "backup":
            result = backup()
            print(result.message)
            return 0
        if command == "restore":
            result = restore()
            print(result.message)
            for path in result.changed:
                print(f"updated {path}")
            return 0
        if command == "sync":
            keep = None
            if args.keep_local:
                keep = "local"
            elif args.use_remote:
                keep = "remote"
            try:
                result = sync(keep=keep)
            except SyncConflict as exc:
                if args.auto:
                    _notify("KineticSync needs a choice", str(exc))
                print(f"conflict: {exc}", file=sys.stderr)
                return 2
            print(result.message)
            return 0
        if command == "enable":
            systemd_units.enable()
            print("automatic sync enabled")
            print(systemd_units.status())
            return 0
        if command == "pause":
            systemd_units.pause()
            print("automatic sync paused")
            print(systemd_units.status())
            return 0
        if command == "disable":
            systemd_units.disable()
            print("automatic sync disabled")
            return 0
        if command == "interval":
            paths = Paths.default()
            options = load_options(paths)
            if args.days is None and args.hours is None:
                print(options.interval_label())
                return 0
            days = options.sync_days if args.days is None else args.days
            hours = options.sync_hours if args.hours is None else args.hours
            days, hours = save_interval(paths, days, hours)
            if systemd_units.status_snapshot().get("automatic_enabled"):
                systemd_units.reload_units()
            print(load_options(paths).interval_label())
            return 0
        if command == "status":
            auth = auth_status()
            paths = Paths.default()
            print("github: " + (auth["login"] if auth["signed_in"] else "signed out"))
            print("repository: " + (load_config(paths)["repo"] or "not chosen"))
            print(status_text(paths))
            options = load_options(paths)
            print(
                "backup: "
                + ", ".join(
                    name
                    for name, enabled in (
                        ("kineticwe", options.kineticwe),
                        ("noctalia", options.noctalia),
                        ("plugins", options.plugins),
                        ("avatar", options.avatar),
                        ("default-choices", options.default_choices),
                    )
                    if enabled
                )
            )
            discovered = discover_default_apps(paths)
            if discovered:
                print("default apps:")
                for app in discovered:
                    selected = "on" if options.app_enabled(app.id) else "off"
                    print(f"  {app.name} ({', '.join(app.roles)}; config backup {selected})")
            else:
                print("default apps: none found in this user's config files")
            print(systemd_units.status())
            return 0
        if command == "login":
            return _login_cli()
        if command == "repo":
            paths = Paths.default()
            if args.name:
                print(select_repo(paths, args.name))
            else:
                print(load_config(paths)["repo"] or "not chosen")
            return 0
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1

    parser.print_help()
    return 1


def _login_cli() -> int:
    return run_login()


def _notify(title: str, body: str) -> None:
    if not shutil.which("notify-send"):
        return
    subprocess.run(["notify-send", title, body], check=False)
