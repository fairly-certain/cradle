<p align="center">
  <img src="docs/assets/icon.svg" alt="Cradle icon" width="84" height="84">
</p>

<h1 align="center">Cradle</h1>

<p align="center">
  <strong>Native mobile device launcher and agent-friendly CLI for Android, iOS, and emulators.</strong><br>
  Written in <a href="https://github.com/anomalyco/blood">Blood</a> · Part of the <a href="https://fairlycertain.dev">Fairly Certain</a> suite.
</p>

<p align="center">
  <a href="https://github.com/fairly-certain/cradle/actions/workflows/ci.yml"><img src="https://github.com/fairly-certain/cradle/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-2B2E33.svg" alt="License: Apache-2.0"></a>
  <img src="https://img.shields.io/badge/platform-macOS%20%7C%20Linux-2B2E33.svg" alt="Platform: macOS | Linux">
  <img src="https://img.shields.io/badge/blood-0.0.23-2B2E33.svg" alt="Blood 0.0.23">
</p>

<p align="center">
  <img src="docs/assets/cradle-mac-overview.png" alt="Cradle native macOS launcher showing physical USB and Wi-Fi phones, iPad, simulators, and AVDs" width="900">
</p>

Cradle replaces brittle `hydraulics`, `adb`, `emulator`, and `simctl` shell aliases with one keyboard-first desktop launcher (`cradle-gui` / `Cradle.app`) and a JSON-first CLI + TUI (`cradle`). It discovers local Android USB and Wi-Fi devices, Android Virtual Devices, macOS iOS devices and simulators, remote [Somewhere](https://github.com/fairly-certain/somewhere) sandboxes, and devices attached to companion machines over SSH, then collapses duplicate USB, Wi-Fi, and mDNS routes for the same physical phone into one row.

## Highlights

- **One phone, one row.** Deduplicates USB, wireless mDNS (`_adb-tls-connect._tcp`), TCP/IP (`ip:port`), and SSH-peer routes for the same physical hardware via canonical serial extraction and `ro.serialno` verification. Switch transports in the inspector or with `--route usb|wifi|local|<peer>`.
- **Single-instance mirroring.** Launching `hydraulics` on a device that is already mirrored queries its session JSON IPC and raises the existing window instead of opening duplicates. Peer-hosted Android devices automatically tunnel ADB over SSH on an ephemeral localhost port.
- **Built-in QR wireless pairing.** Zero-dependency ISO/IEC 18004 QR generator (`cradle pair` in the terminal or **Pair phone** in `cradle-gui`). Scan from Android **Developer options -> Wireless debugging -> Pair device with QR code** to pair and auto-connect.
- **Agent-friendly CLI.** Every command supports `--json`, `--dry-run`, structured JSON errors (`NotFound`, `Ambiguous`, `BusyOwner`, `RouteConflict`, `Unsupported`), explicit `capabilities` / `limitations`, busy-owner and port-conflict guards, and `cradle doctor --json`.
- **Native GPU desktop app.** Monochrome dark UI built on Blood `pkg/ui` (Metal + AppKit on macOS, Wayland/X11 + `wgpu-native` Vulkan on Linux) with GPU vector icons, spring selection highlight, morphing device portrait, inline deep-link opener, bottom logs drawer, and background discovery on startup.

## Wireless QR pairing

Press `⌘P` (`Ctrl+P` on Linux) or run `cradle pair` in a terminal to pair an Android phone over Wi-Fi without typing IP addresses or pairing codes.

<p align="center">
  <img src="docs/assets/cradle-mac-qr.png" alt="Cradle QR wireless debugging pairing panel on macOS" width="900">
</p>

## Agent-friendly CLI

Coding agents can discover deduplicated devices, inspect host tool health, and run guarded actions with deterministic JSON outputs and structured errors:

```bash
# Check installed tools and SSH peer reachability
cradle doctor --json

# List deduplicated physical devices and their available transports
cradle list --peer mac --json

# Target a specific transport route with dry-run preview
cradle mirror oneplus --route wifi --dry-run --json
```

When any `--json` command fails, Cradle exits non-zero and writes a structured error envelope to stdout:

```json
{"ok":false,"error_kind":"NotFound","message":"no target matching 'pixel-99'"}
```

### Full command reference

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

## Quick start

### Requirements

- [Blood](https://github.com/anomalyco/blood) `0.0.23` (`~/.blood/bin/blood`)
- Standard platform tools as needed: `adb`, `hydraulics`, Android `emulator`, Xcode `xcrun` (macOS)
- Linux desktop GUI builds also need `libfreetype-dev`, `libharfbuzz-dev`, `libfontconfig-dev`, `libxcb1-dev`, `libxcb-randr0-dev`, `libwayland-dev`, `libxkbcommon-dev`, and `wgpu-native` v29 in `/usr/local`. macOS links only against built-in Apple frameworks.

### Build and install

```bash
git clone https://github.com/fairly-certain/cradle.git
cd cradle
blood pkg fetch
make check    # blood check --all-errors, blood lint, blood test --release
make install  # installs ~/.local/bin/cradle and ~/.local/bin/cradle-gui
cradle init   # creates ~/.config/cradle/config.toml
cradle doctor # verifies installed tools and SSH peers
```

## Configuration

`cradle init` writes `~/.config/cradle/config.toml` (override with `CRADLE_CONFIG`):

```toml
peers = ["mac"]
wireless = []
peer_timeout_ms = 3000
default_ports = [3000, 8081]
hydraulics_args = ["--stay-awake"] # legacy alias: scrcpy_args
enable_sw = true
enable_ios_pilot = true

[aliases]
"SERIAL12345" = "Pixel 9"
"00008030-0000000000000000" = "Test iPad"
```

## Workspace layout

| Package | Role |
| :--- | :--- |
| `pkg/core` (`cradle_core`) | Pure (`needs {}`) target and device models, multi-transport deduplication, TOML config, fuzzy matching, ISO/IEC 18004 QR v3-L encoder, safety guards |
| `pkg/providers` (`cradle_providers`) | Effect-typed adapters (`Runner`, `Runner.Live`, `Runner.Worker`) for `adb`, `hydraulics`, `emulator`, `xcrun`, `sw`, SSH peers, `doctor`, and optional external CLIs |
| `cmd/cradle` | JSON-first CLI and `pkg/tui` interactive picker |
| `cmd/cradle-gui` | Native GPU desktop launcher built on Blood `pkg/ui` |

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md). All contributions must pass `make check` with zero lint findings.

## Licence

Licensed under the [Apache License, Version 2.0](LICENSE).
