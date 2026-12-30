"""Graphical interface for KineticSync."""

from __future__ import annotations

import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk

from kineticsync import systemd as systemd_units
from kineticsync.github import (
    LoginSession,
    auth_status,
    load_config,
    select_repo,
    suggested_repo_name,
)
from kineticsync.paths import Paths
from kineticsync.sync import SyncConflict, backup, load_state, restore, sync


class SyncWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application) -> None:
        super().__init__(application=app, title="KineticSync")
        self.set_default_size(560, 640)
        self._busy = False
        self._updating_switch = False
        self._login: LoginSession | None = None
        self._login_source = 0
        self.paths = Paths.default()

        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        toolbar.add_top_bar(header)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        content.set_margin_top(18)
        content.set_margin_bottom(18)
        content.set_margin_start(18)
        content.set_margin_end(18)

        intro = Gtk.Label(
            label=(
                "Back up KineticWE and Noctalia settings to a private GitHub "
                "repository, then restore them on another machine."
            ),
            wrap=True,
            xalign=0,
        )
        content.append(intro)

        account_group = Adw.PreferencesGroup(title="GitHub")
        self.github_row = Adw.ActionRow(title="Account")
        self.signin_button = Gtk.Button(label="Sign in")
        self.signin_button.set_valign(Gtk.Align.CENTER)
        self.signin_button.connect("clicked", self.on_signin)
        self.github_row.add_suffix(self.signin_button)
        account_group.add(self.github_row)

        self.repo_entry = Adw.EntryRow(title="Settings repository name")
        self.repo_entry.set_text(suggested_repo_name(self.paths))
        self.save_repo_button = Gtk.Button(label="Save")
        self.save_repo_button.set_valign(Gtk.Align.CENTER)
        self.save_repo_button.connect("clicked", self.on_save_repo)
        self.repo_entry.add_suffix(self.save_repo_button)
        account_group.add(self.repo_entry)
        content.append(account_group)

        status_group = Adw.PreferencesGroup(title="Status")
        self.repo_row = Adw.ActionRow(title="Settings repository")
        self.sync_row = Adw.ActionRow(title="Last sync")
        self.automatic_row = Adw.ActionRow(title="Automatic sync")
        for row in (self.repo_row, self.sync_row, self.automatic_row):
            status_group.add(row)
        content.append(status_group)

        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        buttons.set_homogeneous(True)
        self.backup_button = Gtk.Button(label="Backup this machine")
        self.restore_button = Gtk.Button(label="Restore from GitHub")
        self.sync_button = Gtk.Button(label="Sync")
        self.sync_button.add_css_class("suggested-action")
        self.backup_button.connect("clicked", self.on_backup)
        self.restore_button.connect("clicked", self.on_restore)
        self.sync_button.connect("clicked", self.on_sync)
        buttons.append(self.backup_button)
        buttons.append(self.restore_button)
        buttons.append(self.sync_button)
        content.append(buttons)

        auto_group = Adw.PreferencesGroup(title="Automatic sync")
        self.auto_switch = Adw.SwitchRow(
            title="Sync on login, on a timer, and when settings change"
        )
        self.auto_switch.connect("notify::active", self.on_auto_toggled)
        auto_group.add(self.auto_switch)
        content.append(auto_group)

        log_label = Gtk.Label(label="Activity", xalign=0)
        log_label.add_css_class("heading")
        content.append(log_label)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        scrolled.set_min_content_height(160)
        self.log_view = Gtk.TextView()
        self.log_view.set_editable(False)
        self.log_view.set_cursor_visible(False)
        self.log_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.log_view.set_monospace(True)
        scrolled.set_child(self.log_view)
        content.append(scrolled)

        toolbar.set_content(content)
        self.set_content(toolbar)
        self.refresh_status()
        self.append_log("Ready.")

    def append_log(self, message: str) -> None:
        buffer = self.log_view.get_buffer()
        end = buffer.get_end_iter()
        buffer.insert(end, message.rstrip() + "\n")
        mark = buffer.create_mark(None, buffer.get_end_iter(), False)
        self.log_view.scroll_to_mark(mark, 0.0, True, 0.0, 1.0)

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        for button in (
            self.backup_button,
            self.restore_button,
            self.sync_button,
            self.signin_button,
            self.save_repo_button,
        ):
            button.set_sensitive(not busy)
        self.auto_switch.set_sensitive(not busy)
        self.repo_entry.set_sensitive(not busy)

    def refresh_status(self) -> None:
        auth = auth_status()
        signed_in = bool(auth["signed_in"])
        self.github_row.set_subtitle(str(auth["login"]) if signed_in else "Signed out")
        self.signin_button.set_label("Sign in again" if signed_in else "Sign in")
        repo = load_config(self.paths)["repo"] or "Choose a repository name"
        self.repo_row.set_subtitle(repo)
        if not self.repo_entry.get_text().strip():
            self.repo_entry.set_text(suggested_repo_name(self.paths))
        state = load_state(self.paths)
        self.sync_row.set_subtitle(_format_sync_time(str(state.get("last_sync_at") or "")))
        automatic = bool(systemd_units.status_snapshot()["automatic_enabled"])
        self.automatic_row.set_subtitle("Enabled" if automatic else "Disabled")
        self._updating_switch = True
        self.auto_switch.set_active(automatic)
        self._updating_switch = False

    def on_signin(self, _button: Gtk.Button) -> None:
        if self._login is not None:
            return
        try:
            session = LoginSession()
            session.start()
        except Exception as exc:  # noqa: BLE001
            self.append_log(f"Error: {exc}")
            return
        self._login = session
        self.append_log("Starting GitHub sign-in...")
        self._login_source = GLib.timeout_add(250, self.poll_login)

    def poll_login(self) -> bool:
        session = self._login
        if session is None:
            return False
        session.poll()
        if session.code and not getattr(self, "_login_dialog_shown", False):
            self._login_dialog_shown = True
            self.show_login_dialog(session.code)
        if session.finished():
            session.close()
            self._login = None
            self._login_dialog_shown = False
            self.refresh_status()
            if auth_status()["signed_in"]:
                self.append_log("Signed in to GitHub.")
            else:
                detail = session.output.strip() or "GitHub sign-in did not finish."
                self.append_log(detail)
            return False
        return True

    def show_login_dialog(self, code: str) -> None:
        dialog = Adw.AlertDialog(
            heading="Sign in to GitHub",
            body=(
                f"Enter this code in the browser window:\n\n{code}\n\n"
                "KineticSync will continue after GitHub accepts the sign-in."
            ),
        )
        dialog.add_response("close", "Close")
        dialog.present(self)
        self.append_log(f"GitHub sign-in code: {code}")

    def on_save_repo(self, _button: Gtk.Button) -> None:
        name = self.repo_entry.get_text()
        self.run_action("Saving repository name...", lambda: self._save_repo(name))

    def _save_repo(self, name: str) -> str:
        repo = select_repo(self.paths, name)
        return f"Settings repository set to {repo}."

    def on_backup(self, _button: Gtk.Button) -> None:
        self.run_action("Backing up this machine...", lambda: backup(self.paths).message)

    def on_restore(self, _button: Gtk.Button) -> None:
        self.run_action("Restoring from GitHub...", lambda: restore(self.paths).message)

    def on_sync(self, _button: Gtk.Button) -> None:
        self.run_action("Syncing with GitHub...", lambda: sync(self.paths).message)

    def on_auto_toggled(self, row: Adw.SwitchRow, _param) -> None:
        if self._updating_switch or self._busy:
            return
        if row.get_active():
            self.run_action("Enabling automatic sync...", self._enable_now)
        else:
            self.run_action("Disabling automatic sync...", self._disable_now)

    def run_action(self, start_message: str, action) -> None:
        if self._busy:
            return
        self.set_busy(True)
        self.append_log(start_message)

        def worker() -> None:
            try:
                message = action()
            except SyncConflict as exc:
                GLib.idle_add(self.show_conflict, str(exc))
            except Exception as exc:  # noqa: BLE001
                GLib.idle_add(self.finish_action, f"Error: {exc}")
            else:
                GLib.idle_add(self.finish_action, message)

        threading.Thread(target=worker, daemon=True).start()

    def show_conflict(self, message: str) -> bool:
        self.append_log(message)
        self.set_busy(False)
        dialog = Adw.AlertDialog(
            heading="Settings changed in two places",
            body="This machine and GitHub both have newer settings. Choose which side to keep.",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("local", "Keep this machine")
        dialog.add_response("remote", "Use GitHub")
        dialog.set_response_appearance("local", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect("response", self.on_conflict_response)
        dialog.present(self)
        return False

    def on_conflict_response(self, _dialog: Adw.AlertDialog, response: str) -> None:
        if response == "local":
            self.run_action("Keeping this machine...", lambda: sync(self.paths, keep="local").message)
        elif response == "remote":
            self.run_action("Using GitHub settings...", lambda: sync(self.paths, keep="remote").message)
        else:
            self.append_log("Sync cancelled.")
            self.refresh_status()

    def finish_action(self, message: str) -> bool:
        self.append_log(message)
        self.set_busy(False)
        self.refresh_status()
        return False

    @staticmethod
    def _enable_now() -> str:
        systemd_units.enable()
        return "Automatic sync enabled.\n" + systemd_units.status()

    @staticmethod
    def _disable_now() -> str:
        systemd_units.disable()
        return "Automatic sync disabled."


class SyncApplication(Adw.Application):
    def __init__(self) -> None:
        super().__init__(application_id="dev.livedierepeat.KineticSync")
        self.connect("activate", self.on_activate)

    def on_activate(self, _app: Adw.Application) -> None:
        window = self.props.active_window
        if window is None:
            window = SyncWindow(self)
        window.present()


def _format_sync_time(value: str) -> str:
    if not value:
        return "Never"
    try:
        from datetime import datetime

        parsed = datetime.fromisoformat(value)
        return parsed.astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return value


def run_gui() -> int:
    app = SyncApplication()
    return app.run(None)
