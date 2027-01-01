#!/usr/bin/env python3
import configparser
import glob
import json
import os
import re
import socket
import subprocess
import sys

from PySide6.QtCore import QLockFile, QProcess, Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QGridLayout,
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


def flag_for(country):
    if len(country) != 2 or not country.isalpha():
        return country
    return ''.join(chr(127397 + ord(ch)) for ch in country.upper()) + ' ' + country.upper()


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
        subtitle = QLabel("Choose an application and a route, start the route if needed, then launch.")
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
        self.circuit = QLabel("Circuit nodes will appear after Tor test")
        self.circuit.setObjectName("note")
        self.circuit.setWordWrap(True)
        root.addWidget(self.circuit)

        panels = QHBoxLayout()
        panels.setSpacing(18)
        left_card, self.left = self.make_panel("Applications", "Search and drag an app to the right")
        right_card, self.right = self.make_panel("Selected applications", "Drop applications here")
        self.left.addItems(self.apps.keys())
        self.left.setDragEnabled(True)
        self.right.setAcceptDrops(True)
        self.right.setDragDropMode(QListWidget.DropOnly)
        self.right.itemDoubleClicked.connect(lambda _item: self.launch_selected())
        panels.addWidget(left_card, 1)
        panels.addWidget(right_card, 1)
        root.addLayout(panels, 1)

        self.route = QComboBox()
        self.route.addItems(['Tor SOCKS5 127.0.0.1:9050', 'I2P SOCKS5 127.0.0.1:4447', 'Proton VPN system route', 'Windscribe system route', 'Direct no proxy'])
        self.route.currentTextChanged.connect(self.route_changed)
        root.addWidget(self.route)
        actions = QGridLayout()
        actions.setSpacing(10)
        self.launch_button = QPushButton("Launch selected via Tor")
        self.launch_button.setObjectName("primary")
        self.launch_button.clicked.connect(self.launch_selected)
        actions.addWidget(self.launch_button, 0, 0, 1, 3)
        self.route_changed(self.route.currentText())
        buttons = [
            ("Start Tor", self.start_tor),
            ("Stop Tor", self.stop_tor),
            ("New circuit", self.new_circuit),
            ("Test Tor", self.test_tor),
            ("Tor Browser", self.open_tor_browser),
            ("Anonymity check", self.open_check), ("Start route", self.start_route), ("Stop route", self.stop_route), ("Route status", self.route_status),
        ]
        for index, (text, handler) in enumerate(buttons):
            button = QPushButton(text)
            button.clicked.connect(handler)
            actions.addWidget(button, 1 + index // 3, index % 3)
        root.addLayout(actions)

        note = QLabel("Routes: Tor and I2P use SOCKS5. Proton VPN and Windscribe are system-wide VPNs, connect them first, then launch. Tails and Whonix cannot run inside this app. Anonymity: Chromium uses SOCKS5 with WebRTC UDP blocked and a separate profile. Other apps use torsocks, which can leak UDP or DNS in some apps. For web anonymity, Tor Browser is safer than Brave.")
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

    def test_failed(self, _error):
        self.test_process = None
        self.set_status("Tor test failed. Start Tor and try again.")

    def control_command(self, sock, stream, command):
        line_end = chr(13) + chr(10)
        sock.sendall((command + line_end).encode())
        lines = []
        while True:
            line = stream.readline().decode(errors="replace").rstrip()
            if not line:
                break
            lines.append(line)
            if line.startswith("250+"):
                while True:
                    extra = stream.readline().decode(errors="replace").rstrip()
                    lines.append(extra)
                    if extra == ".":
                        break
            if line.startswith("250 ") or line.startswith("5"):
                break
        return lines

    def lookup_country(self):
        try:
            with open(COOKIE, "rb") as handle:
                cookie = handle.read().hex()
            with socket.create_connection(CONTROL, timeout=5) as sock:
                stream = sock.makefile("rb")
                self.control_command(sock, stream, "AUTHENTICATE " + cookie)
                circuit_lines = self.control_command(sock, stream, "GETINFO circuit-status")
                circuits = []
                for line in circuit_lines:
                    match = re.match(r"[0-9]+ BUILT ([^ ]+).*PURPOSE=GENERAL", line)
                    if match:
                        circuits.append(match.group(1).split(","))
                chosen_nodes = []
                for path in circuits:
                    nodes = []
                    for entry in path:
                        fingerprint, _, nickname = entry.lstrip("$").partition("~")
                        ns = self.control_command(sock, stream, "GETINFO ns/id/" + fingerprint)
                        ip = "unknown"
                        for ns_line in ns:
                            if ns_line.startswith("r "):
                                parts = ns_line.split()
                                if len(parts) >= 7:
                                    ip = parts[6]
                        country = "??"
                        if ip != "unknown":
                            for country_line in self.control_command(sock, stream, "GETINFO ip-to-country/" + ip):
                                if "=" in country_line:
                                    country = country_line.rsplit("=", 1)[-1].upper()
                        nodes.append((nickname or fingerprint[:8], ip, country))
                    if nodes and nodes[-1][1] == self.exit_ip:
                        chosen_nodes = nodes
                        break
                    if not chosen_nodes:
                        chosen_nodes = nodes
                self.control_command(sock, stream, "QUIT")
            if not chosen_nodes:
                raise RuntimeError("no general circuit")
            labels = ["Guard", "Middle", "Exit"]
            parts = []
            for index, (nickname, ip, country) in enumerate(chosen_nodes):
                label = labels[index] if index < len(labels) else "Node " + str(index + 1)
                parts.append(label + ": " + nickname + " · " + ip + " · " + flag_for(country))
            self.set_status("Tor works · exit IP " + str(self.exit_ip) + " · " + flag_for(chosen_nodes[-1][2]))
            self.circuit.setText("Circuit  " + "  →  ".join(parts))
        except Exception as exc:
            self.set_status("Tor works · exit IP " + str(self.exit_ip) + " · country lookup failed")
            self.circuit.setText("Circuit lookup failed: " + str(exc))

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

    def open_tor_browser(self):
        subprocess.Popen(['torbrowser-launcher'], start_new_session=True)
        self.set_status('Opening Tor Browser')

    def open_check(self):
        subprocess.Popen(['brave', '--proxy-server=socks5://' + SOCKS, '--user-data-dir=' + os.path.expanduser('~/.config/tor-launcher-brave'), 'https://check.torproject.org/'], start_new_session=True)
        self.set_status('Opening anonymity check through Tor')

    def route_changed(self, text):
        short = text.split()[0]
        self.launch_button.setText("Launch selected app via " + short)
        self.set_status("1. Select app. 2. Start route if needed. 3. Press Launch selected app via " + short + (". I2P only opens .i2p addresses, not normal websites." if short == "I2P" else ""))

    def route_command(self, action):
        route = self.route.currentText()
        if route.startswith("I2P"):
            return ["i2pd", "--daemon"] if action == "start" else ["pkill", "-f", "i2pd --daemon"] if action == "stop" else ["pgrep", "-a", "i2pd"]
        if route.startswith("Proton"):
            return ["protonvpn-app"] if action == "start" else ["pkill", "-f", "protonvpn-app"] if action == "stop" else ["pgrep", "-a", "protonvpn-app"]
        if route.startswith("Windscribe"):
            return ["windscribe", "connect"] if action == "start" else ["windscribe", "disconnect"] if action == "stop" else ["windscribe", "status"]
        return None

    def run_route(self, action):
        route = self.route.currentText()
        if route.startswith("Tor"):
            return self.start_tor() if action == "start" else self.stop_tor() if action == "stop" else self.test_tor()
        command = self.route_command(action)
        if not command:
            self.set_status(route + " needs no start")
            return
        import shutil
        if not shutil.which(command[0]):
            install = "sudo pacman -S --needed i2pd" if route.startswith("I2P") else "sudo pacman -S --needed proton-vpn-gtk-app" if route.startswith("Proton") else "yay -S windscribe-cli"
            self.set_status(route + " not installed. Run: " + install)
            return
        if route.startswith("Proton") and action == "start":
            subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            self.set_status("Proton VPN app opened. Log in and connect there, then launch your app via Proton.")
            return
        result = subprocess.run(command, capture_output=True, text=True, timeout=30)
        output = (result.stdout or result.stderr).strip().splitlines()
        self.set_status(output[-1] if output else route + " " + action + " done")

    def start_route(self):
        self.run_route("start")

    def stop_route(self):
        self.run_route("stop")

    def route_status(self):
        self.run_route("status")

    def launch_selected(self):
        item = self.right.currentItem() or self.left.currentItem()
        if item is None:
            self.set_status("Select an application first")
            return
        name = item.text()
        command = self.apps.get(name, name)
        self.set_status("Launching " + name + " via " + self.route.currentText())
        route = self.route.currentText()
        proxy = SOCKS if route.startswith("Tor") else "127.0.0.1:4447" if route.startswith("I2P") else None
        if command in CHROMIUM:
            profile = os.path.expanduser("~/.config/tor-launcher-" + command)
            args = [command, "--user-data-dir=" + profile, "--force-webrtc-ip-handling-policy=disable_non_proxied_udp", "--disable-features=WebRtcHideLocalIpsWithMdns", "--no-first-run"]
            if proxy:
                args.insert(1, "--proxy-server=socks5://" + proxy)
        elif proxy and route.startswith("Tor"):
            args = ["torsocks", command]
        elif proxy:
            env = dict(os.environ, ALL_PROXY="socks5h://" + proxy, all_proxy="socks5h://" + proxy)
            subprocess.Popen([command], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            self.set_status("Launching " + name + " via " + route)
            return
        else:
            args = [command]
        try:
            subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except Exception as exc:
            self.set_status("Could not launch " + name + ": " + str(exc))

    def apply_style(self):
        self.setStyleSheet("""
            QWidget { background: #060B1E; color: #ffcead; font-family: Noto Sans, sans-serif; font-size: 14px; }
            #title { font-size: 26px; font-weight: 700; color: #ffcead; }
            #subtitle, #hint, #note { color: #6d7db6; }
            #panelTitle { font-size: 16px; font-weight: 700; color: #ffcead; }
            #status { font-size: 15px; font-weight: 600; }
            #dot { color: #92a593; font-size: 18px; }
            #card { background: #040816; border: 1px solid #252e56; border-radius: 6px; }
            QListWidget { background: #030610; border: 1px solid #252e56; border-radius: 4px; padding: 4px; outline: none; }
            QListWidget::item { padding: 8px; border-radius: 3px; }
            QListWidget::item:hover { background: #131a3a; }
            QListWidget::item:selected { background: #252e56; color: #ffcead; }
            QLineEdit, QComboBox { background: #030610; border: 1px solid #252e56; border-radius: 4px; padding: 9px; color: #ffcead; }
            QPushButton { background: #131a3a; border: 1px solid #252e56; border-radius: 4px; padding: 10px; font-weight: 600; color: #ffcead; }
            QPushButton:hover { background: #252e56; }
            #primary { background: #252e56; border-color: #7d82d9; }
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
