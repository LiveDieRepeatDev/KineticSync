"""Kinetic Settings style interface for KineticSync."""

from __future__ import annotations

import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPainterPath
from PySide6.QtWidgets import QApplication, QLineEdit, QWidget

from kineticsync import systemd as systemd_units
from kineticsync.apps import discover_default_apps
from kineticsync.github import (
    auth_status,
    launch_login_terminal,
    load_config,
    select_repo,
    suggested_repo_name,
)
from kineticsync.options import (
    MAX_SYNC_DAYS,
    MAX_SYNC_HOURS,
    BackupOptions,
    load_options,
    save_interval,
    save_options,
)
from kineticsync.paths import Paths
from kineticsync.sync import SyncConflict, backup, load_state, restore, sync
from kineticsync.theme import Palette, load_palette

MARGIN = 18
CARD_RADIUS = 14
ROW_RADIUS = 10


@dataclass
class Hit:
    name: str
    rect: QRect
    enabled: bool = True


class _Bridge(QObject):
    finished = Signal(str)
    conflict = Signal(str)


class SyncWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("KineticSync")
        self.setMinimumSize(560, 640)
        self.resize(660, 820)
        icon = _window_icon()
        if icon is not None:
            self.setWindowIcon(icon)

        self.paths = Paths.default()
        self.palette_data = load_palette(self.paths)
        self._busy = False
        self._updating = False
        self._scroll = 0
        self._content_height = 0
        self._hits: list[Hit] = []
        self._hover = ""
        self._login_process: subprocess.Popen[bytes] | None = None
        self._conflict = ""
        self._log_lines = ["Ready."]
        self._status = {
            "account": "Signed out",
            "repo": "Choose a repository name",
            "sync": "Never",
            "automatic": "Disabled",
        }
        self._automatic = False
        self._paused = False
        self._options = load_options(self.paths)
        self._apps = discover_default_apps(self.paths)
        self._signin_label = "Sign in"

        self.repo_edit = QLineEdit(self)
        self.repo_edit.setText(suggested_repo_name(self.paths))
        self.repo_edit.setPlaceholderText("kineticsync-settings")
        self._style_repo_edit()

        self._bridge = _Bridge()
        self._bridge.finished.connect(self.finish_action)
        self._bridge.conflict.connect(self.show_conflict)

        self._login_timer = QTimer(self)
        self._login_timer.setInterval(400)
        self._login_timer.timeout.connect(self.poll_login)

        self._theme_timer = QTimer(self)
        self._theme_timer.setInterval(2000)
        self._theme_timer.timeout.connect(self.refresh_theme)
        self._theme_timer.start()

        self._status_timer = QTimer(self)
        self._status_timer.setInterval(2000)
        self._status_timer.timeout.connect(self.refresh_automatic)
        self._status_timer.start()

        self.setMouseTracking(True)
        self.refresh_status()

    def refresh_theme(self) -> None:
        palette = load_palette(self.paths)
        if palette == self.palette_data:
            return
        self.palette_data = palette
        self._style_repo_edit()
        self.update()

    def refresh_automatic(self) -> None:
        if self._busy:
            return
        snapshot = systemd_units.status_snapshot()
        automatic = bool(snapshot["automatic_enabled"])
        paused = bool(snapshot.get("automatic_paused"))
        options = load_options(self.paths)
        if (
            automatic == self._automatic
            and paused == self._paused
            and options.sync_days == self._options.sync_days
            and options.sync_hours == self._options.sync_hours
        ):
            return
        self._automatic = automatic
        self._paused = paused
        if self._automatic:
            self._status["automatic"] = "Enabled"
        elif self._paused:
            self._status["automatic"] = "Paused"
        else:
            self._status["automatic"] = "Disabled"
        self._options = options
        self.update()

    def refresh_status(self) -> None:
        auth = auth_status()
        signed_in = bool(auth["signed_in"])
        self._status["account"] = str(auth["login"]) if signed_in else "Signed out"
        self._signin_label = "Sign in again" if signed_in else "Sign in"
        repo = load_config(self.paths)["repo"] or "Choose a repository name"
        self._status["repo"] = repo
        if not self.repo_edit.text().strip():
            self.repo_edit.setText(suggested_repo_name(self.paths))
        state = load_state(self.paths)
        self._status["sync"] = _format_sync_time(str(state.get("last_sync_at") or ""))
        snapshot = systemd_units.status_snapshot()
        self._automatic = bool(snapshot["automatic_enabled"])
        self._paused = bool(snapshot.get("automatic_paused"))
        if self._automatic:
            self._status["automatic"] = "Enabled"
        elif self._paused:
            self._status["automatic"] = "Paused"
        else:
            self._status["automatic"] = "Disabled"
        self._updating = True
        self._options = load_options(self.paths)
        self._apps = discover_default_apps(self.paths)
        self._updating = False
        self.update()

    def append_log(self, message: str) -> None:
        for line in message.rstrip().splitlines() or [""]:
            self._log_lines.append(line)
        self._log_lines = self._log_lines[-200:]
        self.update()

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.repo_edit.setEnabled(not busy and not self._conflict)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        colors = self.palette_data.colors
        painter.fillRect(self.rect(), QColor(colors["surface"]))
        self._hits = []
        painter.save()
        painter.translate(0, -self._scroll)
        self._content_height = self._paint_content(painter)
        painter.restore()
        self._paint_scrollbar(painter)
        if self._conflict:
            self._paint_conflict(painter)
        self._place_repo_edit()

    def wheelEvent(self, event) -> None:  # noqa: N802
        if self._conflict:
            return
        delta = event.angleDelta().y()
        self._set_scroll(self._scroll - delta)
        self.update()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._set_scroll(self._scroll)
        self._place_repo_edit()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        hit = self._hit_at(event.position().toPoint())
        name = hit.name if hit and hit.enabled else ""
        if name != self._hover:
            self._hover = name
            self.setCursor(Qt.CursorShape.PointingHandCursor if name else Qt.CursorShape.ArrowCursor)
            self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or self._busy:
            return
        hit = self._hit_at(event.position().toPoint())
        if hit is None or not hit.enabled:
            return
        self._activate(hit.name)

    def _activate(self, name: str) -> None:
        if name == "signin":
            self.on_signin()
        elif name == "save-repo":
            self.on_save_repo()
        elif name == "backup":
            self.run_action("Backing up this machine...", lambda: backup(self.paths).message)
        elif name == "restore":
            self.run_action("Restoring from GitHub...", lambda: restore(self.paths).message)
        elif name == "sync":
            self.run_action("Syncing with GitHub...", lambda: sync(self.paths).message)
        elif name == "automatic":
            self.on_auto_toggled(not self._automatic)
        elif name in {"days-dec", "days-inc", "hours-dec", "hours-inc"}:
            self.on_interval_step(name)
        elif name.startswith("option:"):
            self.on_backup_option_toggled(name.split(":", 1)[1])
        elif name.startswith("app:"):
            self.on_app_toggled(name.split(":", 1)[1])
        elif name == "conflict-local":
            self._conflict = ""
            self.run_action("Keeping this machine...", lambda: sync(self.paths, keep="local").message)
        elif name == "conflict-remote":
            self._conflict = ""
            self.run_action("Using GitHub settings...", lambda: sync(self.paths, keep="remote").message)
        elif name == "conflict-cancel":
            self._conflict = ""
            self.append_log("Sync cancelled.")
            self.set_busy(False)
            self.refresh_status()

    def on_signin(self) -> None:
        if self._login_process is not None and self._login_process.poll() is None:
            self.append_log("GitHub sign-in is already open in a terminal.")
            return
        try:
            self._login_process = launch_login_terminal()
        except Exception as exc:  # noqa: BLE001
            self.append_log(f"Error: {exc}")
            return
        self.append_log("Opened a terminal with the GitHub sign-in screen.")
        self._login_timer.start()

    def poll_login(self) -> None:
        process = self._login_process
        if process is None:
            self._login_timer.stop()
            return
        if process.poll() is None:
            return
        self._login_timer.stop()
        self._login_process = None
        self.refresh_status()
        if auth_status()["signed_in"]:
            self.append_log("Signed in to GitHub.")
        else:
            self.append_log("GitHub sign-in did not finish.")

    def on_save_repo(self) -> None:
        name = self.repo_edit.text()
        self.run_action("Saving repository name...", lambda: self._save_repo(name))

    def _save_repo(self, name: str) -> str:
        repo = select_repo(self.paths, name)
        return f"Settings repository set to {repo}."

    def on_auto_toggled(self, enabled: bool) -> None:
        if self._updating or self._busy:
            return
        if enabled:
            self.run_action("Enabling automatic sync...", self._enable_now)
        elif self._paused:
            self.run_action("Disabling automatic sync...", self._disable_now)
        else:
            self.run_action("Pausing automatic sync...", self._pause_now)

    def on_interval_step(self, name: str) -> None:
        if self._updating or self._busy:
            return
        days = self._options.sync_days
        hours = self._options.sync_hours
        if name == "days-dec":
            days = max(0, days - 1)
        elif name == "days-inc":
            days = min(MAX_SYNC_DAYS, days + 1)
        elif name == "hours-dec":
            hours = max(0, hours - 1)
        elif name == "hours-inc":
            hours = min(MAX_SYNC_HOURS, hours + 1)
        days, hours = save_interval(self.paths, days, hours)
        self._options.sync_days = days
        self._options.sync_hours = hours
        self._refresh_watch_units()
        self.append_log(f"Automatic sync interval set to {self._options.interval_label()}.")
        self.update()

    def on_backup_option_toggled(self, key: str) -> None:
        if self._updating or self._busy:
            return
        current = getattr(self._options, key)
        setattr(self._options, key, not current)
        save_options(self.paths, self._options)
        self._refresh_watch_units()
        self.append_log("Saved backup choices.")

    def on_app_toggled(self, app_id: str) -> None:
        if self._updating or self._busy:
            return
        selected = list(self._options.apps)
        if app_id in selected:
            selected.remove(app_id)
        else:
            selected.append(app_id)
        self._options.apps = selected
        save_options(self.paths, self._options)
        self._refresh_watch_units()
        self.append_log("Saved backup choices.")

    def run_action(self, start_message: str, action) -> None:
        if self._busy:
            return
        self.set_busy(True)
        self.append_log(start_message)

        def worker() -> None:
            try:
                message = action()
            except SyncConflict as exc:
                self._bridge.conflict.emit(str(exc))
            except Exception as exc:  # noqa: BLE001
                self._bridge.finished.emit(f"Error: {exc}")
            else:
                self._bridge.finished.emit(message)

        threading.Thread(target=worker, daemon=True).start()

    def show_conflict(self, message: str) -> None:
        self.append_log(message)
        self._conflict = message
        self.set_busy(False)
        self.repo_edit.setEnabled(False)
        self.update()

    def finish_action(self, message: str) -> None:
        self.append_log(message)
        self.set_busy(False)
        self.refresh_status()

    def _refresh_watch_units(self) -> None:
        if systemd_units.status_snapshot().get("automatic_enabled"):
            systemd_units.reload_units()

    @staticmethod
    def _enable_now() -> str:
        systemd_units.enable()
        return "Automatic sync enabled.\n" + systemd_units.status()

    @staticmethod
    def _pause_now() -> str:
        systemd_units.pause()
        return "Automatic sync paused."

    @staticmethod
    def _disable_now() -> str:
        systemd_units.disable()
        return "Automatic sync disabled."

    def _paint_content(self, painter: QPainter) -> int:
        colors = self.palette_data.colors
        width = self.width() - MARGIN * 2 - 10
        y = 16
        y = self._draw_wrapped(
            painter,
            "Back up KineticWE and Noctalia settings to a private GitHub repository, then restore them on another machine.",
            QRect(MARGIN, y, width, 80),
            colors["on_surface_variant"],
            11,
        )
        y += 14
        y = self._section(painter, "GitHub", y, width)
        y = self._card_github(painter, y, width)
        y += 16
        y = self._section(painter, "Status", y, width)
        y = self._card_status(painter, y, width)
        y += 16
        y = self._action_buttons(painter, y, width)
        y += 16
        y = self._section(painter, "Automatic sync", y, width)
        y = self._card_switches(
            painter,
            y,
            width,
            [
                (
                    "automatic",
                    "Sync on login, on a timer, and when settings change",
                    "Keeps this machine and GitHub in step after you sign in. Turning this off pauses automatic sync.",
                    self._automatic,
                )
            ],
        )
        y += 10
        y = self._card_interval(painter, y, width)
        y += 16
        y = self._section(painter, "What to back up", y, width)
        y = self._draw_wrapped(
            painter,
            "KineticWE, Noctalia, plugins, and the avatar stay on unless you turn them off.",
            QRect(MARGIN, y, width, 60),
            colors["on_surface_variant"],
            10,
        )
        y += 8
        y = self._card_switches(
            painter,
            y,
            width,
            [
                ("option:kineticwe", "KineticWE settings", "Keybinds, appearance, window rules, and portable compositor settings", self._options.kineticwe),
                ("option:noctalia", "Noctalia settings", "Bar layout, widgets, plugin settings, and shell options", self._options.noctalia),
                ("option:plugins", "Local plugin folders", "Path plugin sources listed in Noctalia settings", self._options.plugins),
                ("option:avatar", "Avatar image", "The avatar file named in Noctalia settings", self._options.avatar),
                ("option:default_choices", "Default app choices", "The terminal, browser, and other defaults stored in this user's config files", self._options.default_choices),
            ],
        )
        y += 16
        y = self._section(painter, "Default app configs", y, width)
        y = self._draw_wrapped(
            painter,
            "These apps come from this user's KineticWE and Noctalia default-app files. Turn one on to back up that app's config files.",
            QRect(MARGIN, y, width, 60),
            colors["on_surface_variant"],
            10,
        )
        y += 8
        if self._apps:
            rows = [
                (f"app:{app.id}", app.name, app.subtitle, self._options.app_enabled(app.id))
                for app in self._apps
            ]
        else:
            rows = [
                (
                    "apps-empty",
                    "No default apps found",
                    "Set defaults in KineticWE or Noctalia, then reopen KineticSync.",
                    False,
                )
            ]
        y = self._card_switches(painter, y, width, rows, toggles=bool(self._apps))
        y += 16
        y = self._section(painter, "Activity", y, width)
        y = self._card_log(painter, y, width)
        return y + 18

    def _card_github(self, painter: QPainter, y: int, width: int) -> int:
        colors = self.palette_data.colors
        card = QRect(MARGIN, y, width, 148)
        self._fill_card(painter, card)
        self._text(painter, "Account", MARGIN + 16, y + 16, colors["on_surface"], 12, True)
        self._text(painter, self._status["account"], MARGIN + 16, y + 36, colors["on_surface_variant"], 10)
        button = QRect(card.right() - 132, y + 18, 116, 34)
        self._button(painter, "signin", button, self._signin_label, primary=False)
        self._text(painter, "Settings repository name", MARGIN + 16, y + 72, colors["on_surface"], 12, True)
        field = QRect(MARGIN + 16, y + 96, width - 132, 36)
        self._repo_field = field
        save = QRect(field.right() + 8, y + 96, 84, 36)
        self._button(painter, "save-repo", save, "Save", primary=True)
        return card.bottom() + 1

    def _card_status(self, painter: QPainter, y: int, width: int) -> int:
        colors = self.palette_data.colors
        rows = (
            ("Settings repository", self._status["repo"]),
            ("Last sync", self._status["sync"]),
            ("Automatic sync", self._status["automatic"]),
        )
        card = QRect(MARGIN, y, width, 16 + len(rows) * 52)
        self._fill_card(painter, card)
        row_y = y + 8
        for title, value in rows:
            self._text(painter, title, MARGIN + 16, row_y + 8, colors["on_surface"], 12, True)
            self._text(painter, value, MARGIN + 16, row_y + 28, colors["on_surface_variant"], 10)
            row_y += 52
        return card.bottom() + 1

    def _action_buttons(self, painter: QPainter, y: int, width: int) -> int:
        gap = 8
        button_width = (width - gap * 2) // 3
        labels = (
            ("backup", "Backup this machine", False),
            ("restore", "Restore from GitHub", False),
            ("sync", "Sync", True),
        )
        for index, (name, label, primary) in enumerate(labels):
            rect = QRect(MARGIN + index * (button_width + gap), y, button_width, 40)
            self._button(painter, name, rect, label, primary=primary)
        return y + 40

    def _card_interval(self, painter: QPainter, y: int, width: int) -> int:
        colors = self.palette_data.colors
        card = QRect(MARGIN, y, width, 92)
        self._fill_card(painter, card)
        self._text(painter, "Sync every", MARGIN + 16, y + 14, colors["on_surface"], 12, True)
        self._text(
            painter,
            self._options.interval_label(),
            MARGIN + 16,
            y + 36,
            colors["on_surface_variant"],
            10,
        )
        self._stepper(painter, "days", "Days", self._options.sync_days, MARGIN + 16, y + 56)
        self._stepper(painter, "hours", "Hours", self._options.sync_hours, MARGIN + 220, y + 56)
        return card.bottom() + 1

    def _stepper(
        self,
        painter: QPainter,
        key: str,
        label: str,
        value: int,
        x: int,
        y: int,
    ) -> None:
        colors = self.palette_data.colors
        self._text(painter, label, x, y, colors["on_surface_variant"], 10)
        minus = QRect(x + 52, y - 4, 28, 24)
        plus = QRect(x + 118, y - 4, 28, 24)
        value_rect = QRect(x + 82, y - 4, 34, 24)
        self._button(painter, f"{key}-dec", minus, "−", primary=False)
        self._centered(painter, str(value), value_rect, colors["on_surface"], 11, True)
        self._button(painter, f"{key}-inc", plus, "+", primary=False)

    def _card_switches(
        self,
        painter: QPainter,
        y: int,
        width: int,
        rows: list[tuple[str, str, str, bool]],
        toggles: bool = True,
    ) -> int:
        colors = self.palette_data.colors
        heights = [self._switch_row_height(subtitle, width) for _name, _title, subtitle, _on in rows]
        card = QRect(MARGIN, y, width, 8 + sum(heights))
        self._fill_card(painter, card)
        row_y = y + 4
        for (name, title, subtitle, enabled), height in zip(rows, heights, strict=True):
            self._text(painter, title, MARGIN + 16, row_y + 10, colors["on_surface"], 12, True)
            self._draw_wrapped(
                painter,
                subtitle,
                QRect(MARGIN + 16, row_y + 30, width - 92, height - 36),
                colors["on_surface_variant"],
                10,
            )
            if toggles and name != "apps-empty":
                toggle = QRect(card.right() - 62, row_y + (height - 24) // 2, 46, 24)
                self._toggle(painter, name, toggle, enabled)
            row_y += height
        return card.bottom() + 1

    def _card_log(self, painter: QPainter, y: int, width: int) -> int:
        colors = self.palette_data.colors
        line_height = 18
        visible = self._log_lines[-12:]
        height = max(140, 20 + len(visible) * line_height)
        card = QRect(MARGIN, y, width, height)
        self._fill_card(painter, card)
        text_y = y + 12
        for line in visible:
            self._text(painter, line, MARGIN + 14, text_y, colors["on_surface_variant"], 10)
            text_y += line_height
        return card.bottom() + 1

    def _paint_conflict(self, painter: QPainter) -> None:
        colors = self.palette_data.colors
        painter.fillRect(self.rect(), QColor(0, 0, 0, 150))
        width = min(460, self.width() - 48)
        card = QRect((self.width() - width) // 2, (self.height() - 220) // 2, width, 220)
        self._fill_round(painter, card, QColor(colors["surface_container"]), CARD_RADIUS)
        self._text(painter, "Settings changed in two places", card.x() + 18, card.y() + 18, colors["on_surface"], 13, True)
        self._draw_wrapped(
            painter,
            "This machine and GitHub both have newer settings. Choose which side to keep.",
            QRect(card.x() + 18, card.y() + 48, card.width() - 36, 60),
            colors["on_surface_variant"],
            11,
        )
        buttons = (
            ("conflict-cancel", "Cancel", False),
            ("conflict-local", "Keep this machine", True),
            ("conflict-remote", "Use GitHub", False),
        )
        button_width = (card.width() - 48) // 3
        for index, (name, label, primary) in enumerate(buttons):
            rect = QRect(card.x() + 16 + index * (button_width + 8), card.bottom() - 56, button_width, 36)
            self._button(painter, name, rect, label, primary=primary, overlay=True)

    def _paint_scrollbar(self, painter: QPainter) -> None:
        overflow = self._content_height - self.height()
        if overflow <= 0:
            return
        colors = self.palette_data.colors
        track = QRect(self.width() - 8, 8, 4, self.height() - 16)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(colors["surface_container"]))
        painter.drawRoundedRect(track, 2, 2)
        thumb_height = max(32, int(track.height() * self.height() / self._content_height))
        travel = track.height() - thumb_height
        thumb_y = track.y() + int(travel * self._scroll / overflow)
        painter.setBrush(QColor(colors["outline_variant"]))
        painter.drawRoundedRect(QRect(track.x(), thumb_y, track.width(), thumb_height), 2, 2)

    def _section(self, painter: QPainter, title: str, y: int, width: int) -> int:
        self._text(painter, title, MARGIN, y, self.palette_data.colors["secondary"], 13, True)
        return y + 26

    def _button(
        self,
        painter: QPainter,
        name: str,
        rect: QRect,
        label: str,
        primary: bool,
        overlay: bool = False,
    ) -> None:
        colors = self.palette_data.colors
        enabled = not self._busy or overlay
        if primary:
            fill = colors["primary"] if enabled else colors["surface_container_high"]
            text = colors["on_primary"] if enabled else colors["on_surface_variant"]
        else:
            fill = colors["surface_container_high"]
            if self._hover == name and enabled:
                fill = colors["surface_container_highest"]
            text = colors["on_surface"] if enabled else colors["on_surface_variant"]
        self._fill_round(painter, rect, QColor(fill), 10)
        self._centered(painter, label, rect, text, 11, True)
        hit = self._viewport_rect(rect, overlay)
        if hit is not None:
            self._hits.append(Hit(name, hit, enabled))

    def _toggle(self, painter: QPainter, name: str, rect: QRect, enabled_on: bool) -> None:
        colors = self.palette_data.colors
        enabled = not self._busy
        track = colors["primary"] if enabled_on else colors["surface_container_highest"]
        if not enabled:
            track = colors["outline_variant"]
        self._fill_round(painter, rect, QColor(track), rect.height() / 2)
        knob = 18
        knob_x = rect.right() - knob - 3 if enabled_on else rect.x() + 3
        knob_rect = QRect(knob_x, rect.y() + 3, knob, knob)
        knob_color = colors["on_primary"] if enabled_on else colors["on_surface"]
        self._fill_round(painter, knob_rect, QColor(knob_color), knob / 2)
        hit = self._viewport_rect(rect.adjusted(-8, -8, 8, 8), False)
        if hit is not None:
            self._hits.append(Hit(name, hit, enabled))

    def _fill_card(self, painter: QPainter, rect: QRect) -> None:
        self._fill_round(painter, rect, QColor(self.palette_data.colors["surface_container"]), CARD_RADIUS)

    def _fill_round(self, painter: QPainter, rect: QRect, color: QColor, radius: float) -> None:
        path = QPainterPath()
        path.addRoundedRect(QRectF(rect), radius, radius)
        painter.fillPath(path, color)

    def _text(
        self,
        painter: QPainter,
        text: str,
        x: int,
        y: int,
        color: str,
        size: int,
        bold: bool = False,
    ) -> None:
        painter.setFont(_font(size, bold))
        painter.setPen(QColor(color))
        painter.drawText(x, y + QFontMetrics(painter.font()).ascent(), text)

    def _centered(self, painter: QPainter, text: str, rect: QRect, color: str, size: int, bold: bool) -> None:
        painter.setFont(_font(size, bold))
        painter.setPen(QColor(color))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _draw_wrapped(
        self,
        painter: QPainter,
        text: str,
        rect: QRect,
        color: str,
        size: int,
    ) -> int:
        painter.setFont(_font(size, False))
        painter.setPen(QColor(color))
        bounds = painter.boundingRect(rect, Qt.TextFlag.TextWordWrap, text)
        painter.drawText(rect, Qt.TextFlag.TextWordWrap, text)
        return rect.y() + max(bounds.height(), QFontMetrics(painter.font()).height())

    def _switch_row_height(self, subtitle: str, width: int) -> int:
        metrics = QFontMetrics(_font(10, False))
        bounds = metrics.boundingRect(QRect(0, 0, width - 92, 80), Qt.TextFlag.TextWordWrap, subtitle)
        return max(64, 40 + bounds.height())

    def _viewport_rect(self, rect: QRect, overlay: bool) -> QRect | None:
        if overlay:
            return QRect(rect)
        shifted = QRect(rect)
        shifted.translate(0, -self._scroll)
        if shifted.bottom() < 0 or shifted.top() > self.height():
            return None
        return shifted

    def _hit_at(self, point) -> Hit | None:
        hits = self._hits
        if self._conflict:
            hits = [hit for hit in hits if hit.name.startswith("conflict-")]
        for hit in reversed(hits):
            if hit.rect.contains(point):
                return hit
        return None

    def _set_scroll(self, value: int) -> None:
        overflow = max(0, self._content_height - self.height())
        self._scroll = max(0, min(value, overflow))
        self._place_repo_edit()

    def _place_repo_edit(self) -> None:
        field = getattr(self, "_repo_field", None)
        if field is None or self._conflict:
            self.repo_edit.hide()
            return
        placed = QRect(field)
        placed.translate(0, -self._scroll)
        self.repo_edit.setGeometry(placed.adjusted(10, 2, -10, -2))
        self.repo_edit.setVisible(placed.bottom() > 0 and placed.top() < self.height())

    def _style_repo_edit(self) -> None:
        colors = self.palette_data.colors
        self.repo_edit.setStyleSheet(
            f"""
            QLineEdit {{
                background: {colors["surface_container_high"]};
                color: {colors["on_surface"]};
                border: 1px solid {colors["outline_variant"]};
                border-radius: 8px;
                padding: 4px 8px;
                selection-background-color: {colors["primary"]};
                selection-color: {colors["on_primary"]};
            }}
            """
        )
        self.repo_edit.setFont(_font(11, False))

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(660, 820)


def _font(size: int, bold: bool) -> QFont:
    font = QFont("Noto Sans")
    font.setPointSize(size)
    font.setBold(bold)
    return font


def _window_icon() -> QIcon | None:
    candidates = [
        Path.home() / ".local/share/icons/hicolor/256x256/apps/kineticsync.png",
        Path("/usr/share/icons/hicolor/256x256/apps/kineticsync.png"),
        Path(__file__).resolve().parents[2] / "packaging/icons/kineticsync.png",
    ]
    for path in candidates:
        if path.is_file():
            return QIcon(str(path))
    return None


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
    try:
        app = QApplication.instance() or QApplication(sys.argv)
    except Exception as exc:  # noqa: BLE001
        print(f"KineticSync needs PySide6 for the graphical interface: {exc}", file=sys.stderr)
        return 1
    app.setApplicationName("KineticSync")
    app.setDesktopFileName("kineticsync")
    app.setStyle("Fusion")
    icon = _window_icon()
    if icon is not None:
        app.setWindowIcon(icon)
    systemd_units.start_applet()
    window = SyncWindow()
    window.show()
    return app.exec()
