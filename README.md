# Cradle

Native mobile device launcher for humans and coding agents, written in [Blood](https://github.com/anomalyco/blood).

Cradle replaces hardcoded `scrcpy`, `adb`, `emulator`, and `simctl` shell aliases with one fast, keyboard-first desktop app (`cradle-gui` / `Cradle.app`) and JSON-first CLI + TUI (`cradle`). It discovers local Android USB/Wi-Fi devices, Android Virtual Devices, macOS iOS devices and simulators, remote [Somewhere](https://github.com/fairly-certain/somewhere) sandboxes, and devices plugged into companion machines over SSH, then collapses duplicate USB/Wi-Fi/mDNS routes for the same physical phone into one row.

## Features

- **One phone, one row:** Deduplicates USB, wireless mDNS (`_adb-tls-connect._tcp`), TCP/IP (`ip:port`), and SSH-peer routes for the same physical hardware using canonical serial extraction and `ro.serialno` verification. Switch transports in the inspector or with `--route usb|wifi|local|<peer>`.
- **Single-instance mirroring:** Launching `scrcpy` on a device that is already mirrored raises the existing window instead of opening duplicates. Peer-hosted Android devices automatically tunnel ADB over SSH.
- **QR code wireless pairing:** Built-in zero-dependency ISO/IEC 18004 QR code generator (`cradle pair` in the terminal or **Pair phone** in `cradle-gui`). Scan from Android **Developer options > Wireless debugging > Pair device with QR code** to pair and auto-connect.
- **Agent-friendly CLI:** Every command supports `--json`, `--dry-run`, structured `ErrorOutput` JSON errors (`NotFound`, `Ambiguous`, `BusyOwner`, `RouteConflict`, `Unsupported`), explicit `capabilities` / `limitations`, busy-owner guards, route-conflict guards, and `cradle doctor --json`.
- **Native GPU desktop launcher:** Monochrome dark UI built on Blood `pkg/ui` (Metal + AppKit on macOS, Wayland/X11 + `wgpu-native` Vulkan on Linux) with custom GPU vector icons, spring selection highlight, morphing device portrait, inline deep-link opener, bottom logs drawer, and background discovery on startup.

## Quick start

### Requirements
- [Blood](https://github.com/anomalyco/blood) `0.0.23` (`~/.blood/bin/blood`)
- Standard platform tools as needed: `adb`, `scrcpy`, Android `emulator`, Xcode `xcrun` (macOS)
- Linux desktop GUI builds also need `libfreetype-dev`, `libharfbuzz-dev`, `libfontconfig-dev`, `libxcb1-dev`, `libxcb-randr0-dev`, `libwayland-dev`, `libxkbcommon-dev`, and `wgpu-native` v29 in `/usr/local`. macOS links only against built-in Apple frameworks.

### Build and install

```bash
make check    # blood check --all-errors, blood lint, blood test --release
make install  # installs ~/.local/bin/cradle and ~/.local/bin/cradle-gui
cradle init   # creates ~/.config/cradle/config.toml
cradle doctor # checks installed tools and SSH peers
```

## CLI usage

```bash
cradle                                  # Interactive TUI picker
cradle list [--peer mac] [--json]       # Deduplicated devices (add --raw for raw targets)
cradle describe <device> [--route wifi] [--json]
cradle mirror <device> [--route usb] [--dry-run] [--json]
cradle boot <device> [--dry-run] [--json]
cradle pair                             # Terminal QR code for Android Wireless Debugging
cradle pair <host:port> <code>          # Manual 6-digit pairing code
cradle connect <host:port>              # Connect wireless ADB endpoint
cradle open <device> <url> [--force] [--json]
cradle routes <device> [--json]
cradle forward <device> [port ...] [--force] [--json]
cradle debug <device> [--force] [--json]
cradle logs <device> [--lines 100] [--app FILTER] [--follow]
cradle shot <device> [--out PATH] [--to-shelf] [--json]
cradle doctor [--peer mac] [--json]
```

## Desktop shortcuts (`cradle-gui`)

| Shortcut (`⌘` on macOS, `Ctrl` on Linux) | Action |
| :--- | :--- |
| Type, `↑` / `↓`, `Enter` | Filter devices, move selection, mirror or start |
| `⌘1` – `⌘9` | Select and launch row 1–9 |
| `⌘K` / `⌘R` / `⌘P` | Focus search / Refresh / Pair phone via QR |
| `⌘L` / `⌘S` / `⌘F` / `⌘J` | Open link / Screenshot / Forward ports / Toggle logs |
| `Esc` | Close active panel or clear search |
| `⌘Q` / `⌘W` | Quit |

## Configuration

`cradle init` writes `~/.config/cradle/config.toml` (override with `CRADLE_CONFIG`):

```toml
peers = ["mac"]
wireless = []
peer_timeout_ms = 3000
default_ports = [3000, 8081]
scrcpy_args = ["--stay-awake"]
enable_sw = true
enable_ios_pilot = true

[aliases]
"SERIAL12345" = "Pixel 9"
"00008030-0000000000000000" = "Test iPad"
```

## Workspace layout

| Package | Role |
| :--- | :--- |
| `pkg/core` (`cradle_core`) | Pure (`needs {}`) target/device models, multi-transport deduplication, TOML config, fuzzy matching, ISO/IEC 18004 QR v3-L encoder, safety guards |
| `pkg/providers` (`cradle_providers`) | Effect-typed adapters (`Runner`, `Runner.Live`, `Runner.Worker`) for `adb`, `scrcpy`, `emulator`, `xcrun`, `sw`, SSH peers, `doctor`, and optional external CLIs |
| `cmd/cradle` | JSON-first CLI and `pkg/tui` interactive picker |
| `cmd/cradle-gui` | Native GPU desktop launcher built on Blood `pkg/ui` |

## Licence

Licensed under the [Apache License, Version 2.0](LICENSE).
