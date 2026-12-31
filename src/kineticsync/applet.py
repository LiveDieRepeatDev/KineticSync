"""Tray applet with a context menu for KineticSync."""

from __future__ import annotations

import fcntl
import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from kineticsync import systemd as systemd_units
from kineticsync.paths import Paths


class Applet:
    def __init__(self, app: QApplication) -> None:
        self.app = app
        self.tray = QSystemTrayIcon(self._icon(), app)
        self.tray.setToolTip("KineticSync")
        self.menu = QMenu()
        self.status_action = QAction("KineticSync", self.menu)
        self.status_action.setEnabled(False)
        self.open_action = QAction("Open KineticSync", self.menu)
        self.pause_action = QAction("Pause automatic sync", self.menu)
        self.enable_action = QAction("Enable automatic sync", self.menu)
        self.quit_action = QAction("Quit", self.menu)
        self.menu.addAction(self.status_action)
        self.menu.addSeparator()
        self.menu.addAction(self.open_action)
        self.menu.addAction(self.pause_action)
        self.menu.addAction(self.enable_action)
        self.menu.addSeparator()
        self.menu.addAction(self.quit_action)
        self.tray.setContextMenu(self.menu)
        self.open_action.triggered.connect(self.open_gui)
        self.pause_action.triggered.connect(self.pause_sync)
        self.enable_action.triggered.connect(self.enable_sync)
        self.quit_action.triggered.connect(self.app.quit)
        self.tray.activated.connect(self.on_activated)
        self.timer = QTimer(app)
        self.timer.setInterval(2000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()
        self.tray.show()

    def refresh(self) -> None:
        snapshot = systemd_units.status_snapshot()
        enabled = bool(snapshot.get("automatic_enabled"))
        paused = bool(snapshot.get("automatic_paused"))
        interval = str(snapshot.get("interval") or "")
        if enabled:
            label = f"Automatic sync on, every {interval}"
        elif paused:
            label = "Automatic sync paused"
        else:
            label = "Automatic sync off"
        self.status_action.setText(label)
        self.tray.setToolTip(f"KineticSync — {label}")
        self.pause_action.setEnabled(enabled)
        self.enable_action.setEnabled(not enabled)

    def on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in {
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        }:
            self.open_gui()

    def open_gui(self) -> None:
        subprocess.Popen(
            [*systemd_units.executable_argv(), "gui"],
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def pause_sync(self) -> None:
        try:
            systemd_units.pause()
        except Exception as exc:  # noqa: BLE001
            self.tray.showMessage("KineticSync", f"Could not pause automatic sync: {exc}")
        self.refresh()

    def enable_sync(self) -> None:
        try:
            systemd_units.enable()
        except Exception as exc:  # noqa: BLE001
            self.tray.showMessage("KineticSync", f"Could not enable automatic sync: {exc}")
        self.refresh()

    @staticmethod
    def _icon() -> QIcon:
        candidates = [
            Path.home() / ".local/share/icons/hicolor/256x256/apps/kineticsync.png",
            Path("/usr/share/icons/hicolor/256x256/apps/kineticsync.png"),
            Path(__file__).resolve().parents[2] / "packaging/icons/kineticsync.png",
        ]
        for path in candidates:
            if path.is_file():
                return QIcon(str(path))
        return QIcon.fromTheme("kineticsync")


def run_applet() -> int:
    try:
        app = QApplication.instance() or QApplication(sys.argv)
    except Exception as exc:  # noqa: BLE001
        print(f"KineticSync needs PySide6 for the tray applet: {exc}", file=sys.stderr)
        return 1
    if not QSystemTrayIcon.isSystemTrayAvailable():
        print("KineticSync needs a system tray for the applet.", file=sys.stderr)
        return 1

    paths = Paths.default()
    paths.state_dir.mkdir(parents=True, exist_ok=True)
    lock_path = paths.state_dir / "applet.lock"
    lock_file = lock_path.open("w", encoding="utf-8")
    try:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("KineticSync applet is already running.")
        return 0
    lock_file.write(str(os.getpid()))
    lock_file.flush()

    app.setApplicationName("KineticSync")
    app.setDesktopFileName("kineticsync")
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    systemd_units.refresh_timer()
    applet = Applet(app)
    app._kineticsync_applet = applet  # keep the tray alive
    app._kineticsync_lock = lock_file
    return app.exec()
