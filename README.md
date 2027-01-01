# Tor Launcher

Desktop utility to launch selected applications through alternative routes: Tor SOCKS5, I2P SOCKS5, Proton VPN, Windscribe, or direct.

## Important

The route must be installed and running before an application can use it. Selecting a route in the app does not install it.

Use Start route, Stop route and Route status for the selected route. The Tor buttons only control Tor.

## Linux prerequisites

Tor route requires tor, torsocks, PySide6 and curl.

I2P route requires i2pd:

```
sudo pacman -S --needed i2pd
```

Proton VPN route requires Proton VPN and a Proton account:

```
sudo pacman -S --needed proton-vpn-gtk-app
```

Windscribe route requires Windscribe and a Windscribe account:

```
yay -S windscribe-cli
```

Proton VPN and Windscribe are system-wide VPNs. Connect the VPN first, then launch the application with that route selected.

## Windows

Download TorLauncher.exe from Releases.

Windows routing requires the selected service installed and running on Windows first: Tor on SOCKS5 127.0.0.1:9050, I2P on SOCKS5 127.0.0.1:4447, or Proton VPN or Windscribe connected system-wide. The Windows build does not install Tor, I2P, Proton VPN or Windscribe for you.

## Anonymity limits

Tor Browser is safer for web anonymity than Brave or Chrome through SOCKS5. torsocks can leak UDP or DNS in some applications. Never torrent over Tor.
