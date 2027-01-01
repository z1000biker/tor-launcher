#!/usr/bin/env python3
import configparser
import glob
import json
import os
import socket
import subprocess
import sys

from PySide6.QtCore import QLockFile, QProcess, Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

SOCKS = "127.0.0.1:9050"
CONTROL = ("127.0.0.1", 9051)
TORRC = os.path.expanduser("~/.config/tor/torrc")
COOKIE = os.path.expanduser("~/.local/share/tor/control_auth_cookie")
CHROMIUM = {"brave", "google-chrome", "chromium", "microsoft-edge"}


def load_apps():
    apps = {}
    paths = glob.glob("/usr/share/applications/*.desktop")
    paths += glob.glob(os.path.expanduser("~/.local/share/applications/*.desktop"))
    for path in paths:
        parser = configparser.ConfigParser(interpolation=None)
        parser.optionxform = str
        try:
            parser.read(path)
            entry = parser["Desktop Entry"]
        except Exception:
            continue
        if entry.get("Type") != "Application" or not entry.get("Exec"):
            continue
        if entry.get("NoDisplay", "").lower() == "true":
            continue
        name = entry.get("Name", os.path.basename(path))
        command = entry["Exec"].split()[0].strip('"')
        apps[name] = command
    return dict(sorted(apps.items(), key=lambda item: item[0].lower()))


class TorLauncher(QWidget):
    def __init__(self):
        super().__init__()
        self.apps = load_apps()
        self.test_process = None
        self.country_process = None
        self.exit_ip = None
        self.setWindowTitle("Tor Launcher")
        self.resize(980, 680)
        self.setMinimumSize(820, 560)
        self.build_ui()
        self.apply_style()
        QTimer.singleShot(400, self.test_tor)

    def build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(18)

        title = QLabel("Tor Launcher")
        title.setObjectName("title")
        subtitle = QLabel("Choose an application, move it to the Tor side, then launch it through SOCKS5.")
        subtitle.setObjectName("subtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        status_card = QFrame()
        status_card.setObjectName("card")
        status_layout = QHBoxLayout(status_card)
        status_layout.setContentsMargins(18, 14, 18, 14)
        dot = QLabel("●")
        dot.setObjectName("dot")
        self.status = QLabel("Checking Tor…")
        self.status.setObjectName("status")
        self.status.setWordWrap(True)
        status_layout.addWidget(dot)
        status_layout.addWidget(self.status, 1)
        root.addWidget(status_card)

        panels = QHBoxLayout()
        panels.setSpacing(18)
        left_card, self.left = self.make_panel("Applications", "Search and drag an app to the right")
        right_card, self.right = self.make_panel("Launch through Tor", "Drop applications here")
        self.left.addItems(self.apps.keys())
        self.left.setDragEnabled(True)
        self.right.setAcceptDrops(True)
        self.right.setDragDropMode(QListWidget.DropOnly)
        self.right.itemDoubleClicked.connect(lambda _item: self.launch_selected())
        panels.addWidget(left_card, 1)
        panels.addWidget(right_card, 1)
        root.addLayout(panels, 1)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.launch_button = QPushButton("Launch selected via Tor")
        self.launch_button.setObjectName("primary")
        self.launch_button.clicked.connect(self.launch_selected)
        actions.addWidget(self.launch_button, 2)
        for text, handler in [
            ("Start Tor", self.start_tor),
            ("Stop Tor", self.stop_tor),
            ("New circuit", self.new_circuit),
            ("Test Tor", self.test_tor),
        ]:
            button = QPushButton(text)
            button.clicked.connect(handler)
            actions.addWidget(button, 1)
        root.addLayout(actions)

        note = QLabel("New circuit asks Tor for a fresh route. Already open connections may finish on the old route; new connections use the new circuit.")
        note.setObjectName("note")
        note.setWordWrap(True)
        root.addWidget(note)

    def make_panel(self, heading, hint):
        card = QFrame()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(10)
        title = QLabel(heading)
        title.setObjectName("panelTitle")
        layout.addWidget(title)
        if heading == "Applications":
            search = QLineEdit()
            search.setPlaceholderText("Search applications")
            search.textChanged.connect(self.filter_apps)
            layout.addWidget(search)
        else:
            hint_label = QLabel(hint)
            hint_label.setObjectName("hint")
            layout.addWidget(hint_label)
        listing = QListWidget()
        listing.setAlternatingRowColors(False)
        listing.setSpacing(2)
        layout.addWidget(listing, 1)
        return card, listing

    def filter_apps(self, text):
        needle = text.strip().lower()
        for row in range(self.left.count()):
            item = self.left.item(row)
            item.setHidden(bool(needle) and needle not in item.text().lower())

    def set_status(self, text):
        self.status.setText(text)

    def start_tor(self):
        self.set_status("Starting Tor…")
        os.makedirs(os.path.dirname(TORRC), exist_ok=True)
        os.makedirs(os.path.expanduser("~/.local/share/tor"), exist_ok=True)
        if not os.path.exists(TORRC):
            with open(TORRC, "w", encoding="utf-8") as handle:
                handle.write("SocksPort 9050\n")
                handle.write("ControlPort 9051\n")
                handle.write("CookieAuthentication 1\n")
                handle.write("DataDirectory " + os.path.expanduser("~/.local/share/tor") + "\n")
        subprocess.Popen(["tor", "-f", TORRC], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        QTimer.singleShot(6000, self.test_tor)

    def stop_tor(self):
        subprocess.Popen(["pkill", "-x", "tor"])
        self.set_status("Tor stopped")

    def test_tor(self):
        if self.test_process is not None:
            return
        self.set_status("Testing Tor route…")
        process = QProcess(self)
        self.test_process = process
        process.finished.connect(self.test_finished)
        process.errorOccurred.connect(self.test_failed)
        process.start("curl", ["-s", "--max-time", "15", "--socks5-hostname", SOCKS, "https://check.torproject.org/api/ip"])

    def test_finished(self, _code, _status):
        process = self.test_process
        self.test_process = None
        if process is None:
            return
        output = bytes(process.readAllStandardOutput()).decode(errors="replace").strip()
        try:
            data = json.loads(output)
        except Exception:
            self.set_status("Tor is not responding on " + SOCKS)
            return
        if data.get("IsTor"):
            self.exit_ip = str(data.get("IP", "unknown"))
            self.set_status("Tor works · exit IP " + self.exit_ip + " · finding country…")
            self.lookup_country()
        else:
            self.set_status("Connected, but this is not a Tor exit · IP " + str(data.get("IP", "unknown")))

    def lookup_country(self):
        if self.country_process is not None:
            return
        process = QProcess(self)
        self.country_process = process
        process.finished.connect(self.country_finished)
        process.errorOccurred.connect(self.country_failed)
        process.start("curl", ["-s", "--max-time", "15", "--socks5-hostname", SOCKS, "https://ipapi.co/json/"])

    def country_finished(self, _code, _status):
        process = self.country_process
        self.country_process = None
        if process is None:
            return
        output = bytes(process.readAllStandardOutput()).decode(errors="replace").strip()
        try:
            data = json.loads(output)
            country = data.get("country_name") or data.get("country") or "unknown country"
            city = data.get("city")
            place = country + (", " + city if city else "")
        except Exception:
            place = "country lookup failed"
        self.set_status("Tor works · exit IP " + str(self.exit_ip) + " · " + place)

    def country_failed(self, _error):
        self.country_process = None
        self.set_status("Tor works · exit IP " + str(self.exit_ip) + " · country lookup failed")

    def test_failed(self, _error):
        self.test_process = None
        self.set_status("Tor test failed. Start Tor and try again.")

    def new_circuit(self):
        self.set_status("Requesting a new Tor circuit…")
        try:
            with open(COOKIE, "rb") as handle:
                cookie = handle.read().hex()
            line_end = chr(13) + chr(10)
            with socket.create_connection(CONTROL, timeout=5) as sock:
                sock.sendall(("AUTHENTICATE " + cookie + line_end).encode())
                auth = sock.recv(4096).decode(errors="replace")
                if "250" not in auth:
                    raise RuntimeError(auth.strip())
                sock.sendall(("SIGNAL NEWNYM" + line_end).encode())
                reply = sock.recv(4096).decode(errors="replace")
                if "250" not in reply:
                    raise RuntimeError(reply.strip())
                sock.sendall(("QUIT" + line_end).encode())
        except Exception as exc:
            self.set_status("New circuit failed. Restart Tor from this app so the control port is enabled. " + str(exc))
            return
        self.set_status("New Tor circuit requested. Checking the new exit…")
        QTimer.singleShot(3500, self.test_tor)

    def launch_selected(self):
        item = self.right.currentItem() or self.left.currentItem()
        if item is None:
            self.set_status("Select an application first")
            return
        name = item.text()
        command = self.apps.get(name, name)
        self.set_status("Launching " + name + " through Tor…")
        if command in CHROMIUM:
            profile = os.path.expanduser("~/.config/tor-launcher-" + command)
            args = [command, "--proxy-server=socks5://" + SOCKS, "--user-data-dir=" + profile]
        else:
            args = ["torsocks", command]
        try:
            subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except Exception as exc:
            self.set_status("Could not launch " + name + ": " + str(exc))

    def apply_style(self):
        self.setStyleSheet("""
            QWidget { background: #10131a; color: #eef1f7; font-family: Noto Sans, sans-serif; font-size: 14px; }
            #title { font-size: 30px; font-weight: 700; color: #ffffff; }
            #subtitle, #hint, #note { color: #9aa6ba; }
            #panelTitle { font-size: 17px; font-weight: 700; color: #ffffff; }
            #status { font-size: 15px; font-weight: 600; }
            #dot { color: #7c5cff; font-size: 20px; }
            #card { background: #181d29; border: 1px solid #293247; border-radius: 16px; }
            QListWidget { background: #111722; border: 1px solid #293247; border-radius: 12px; padding: 6px; outline: none; }
            QListWidget::item { padding: 9px 10px; border-radius: 8px; }
            QListWidget::item:hover { background: #20283a; }
            QListWidget::item:selected { background: #6d4aff; color: white; }
            QLineEdit { background: #111722; border: 1px solid #293247; border-radius: 10px; padding: 10px 12px; color: #eef1f7; }
            QLineEdit:focus { border-color: #7c5cff; }
            QPushButton { background: #232b3d; border: 1px solid #34405c; border-radius: 11px; padding: 11px 14px; font-weight: 600; }
            QPushButton:hover { background: #2b3650; }
            QPushButton:pressed { background: #1b2233; }
            #primary { background: #6d4aff; border-color: #6d4aff; color: white; }
            #primary:hover { background: #7d5cff; }
        """)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Tor Launcher")
    lock = QLockFile("/tmp/tor-launcher.lock")
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        return 0
    window = TorLauncher()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
