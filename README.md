<p align="center">
  <img src="docs/assets/icon.svg" alt="Cradle icon" width="84" height="84">
</p>

<h1 align="center">Cradle</h1>

<p align="center">
  <strong>Native mobile device launcher, agent-friendly CLI, and MCP server for Android, iOS, and emulators.</strong><br>
  Written in <a href="https://github.com/anomalyco/blood">Blood</a> · Part of the <a href="https://fairlycertain.dev">Fairly Certain</a> suite.
</p>

<p align="center">
  <a href="https://github.com/fairly-certain/cradle/actions/workflows/ci.yml"><img src="https://github.com/fairly-certain/cradle/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-2B2E33.svg" alt="License: Apache-2.0"></a>
  <img src="https://img.shields.io/badge/platform-macOS%20%7C%20Linux-2B2E33.svg" alt="Platform: macOS | Linux">
  <img src="https://img.shields.io/badge/blood-0.0.28-2B2E33.svg" alt="Blood 0.0.28">
</p>

<p align="center">
  <img src="docs/assets/cradle-mac-overview.png" alt="Cradle native macOS launcher showing physical USB and Wi-Fi phones, iPad, simulators, and AVDs" width="900">
</p>

Cradle replaces brittle `adb`, `emulator`, and `simctl` shell aliases with one keyboard-first desktop launcher (`cradle-gui` / `Cradle.app`), a JSON-first CLI + TUI (`cradle`), and a native stdio MCP server (`cradle mcp`). It discovers local Android USB and Wi-Fi devices, Android Virtual Devices, macOS iOS devices and simulators, remote [Somewhere](https://github.com/fairly-certain/somewhere) sandboxes, and devices attached to companion machines over SSH, then collapses duplicate USB, Wi-Fi, and mDNS routes for the same physical phone into one row. Android mirroring and device RPCs run natively through [Hydraulics](https://github.com/fairly-certain/hydraulics).

## Highlights

- **One phone, one row.** Deduplicates USB, wireless mDNS (`_adb-tls-connect._tcp`), TCP/IP (`ip:port`), and SSH-peer routes for the same physical hardware via canonical serial extraction and `ro.serialno` verification. Switch transports in the inspector or with `--route usb|wifi|local|<peer>`.
- **Single-instance Hydraulics mirroring.** Launching `cradle mirror` on a device that is already mirrored queries [Hydraulics](https://github.com/fairly-certain/hydraulics) session IPC v2 and raises the existing window instead of opening duplicates. Peer-hosted Android devices route directly through `hydraulics --peer`, and `cradle-gui` receives push-driven live session telemetry.
- **Native MCP server (`cradle mcp`).** Zero-dependency JSON-RPC 2.0 / MCP stdio server exposing 21 typed, annotated, hold- and session-guard-enforced tools (`list_devices`, `device_info`, `ui_tree`, `screenshot`, `act`, `tap`, `swipe`, `type_text`, `press_key`, `open_url`, `launch_app`, `wait_for`, `run_batch`, `get_logs`, `app_state`, `bundle_failure`, `replay_flow`, `fleet_run`, `device_control`, `virtual_display`, `capture_trace`). Runs read-only by default (omitting always-mutating tools from `tools/list`; opt into mutations with `--allow-control`). Emits standalone `initialize` `instructions`, defaults Android `ui_tree` to `compact: true` with `previous_tag`, folds settle/observe into `act` (`observe: true` default), supports `<slug>+d<N>` virtual display targets, and connects through `hydraulics-mux` for millisecond local and SSH-peer responses. Unlisted aliases (`act_and_observe`, `wait_idle`, `wait_change`) remain accepted for backwards compatibility.
- **Fast agent CLI and device RPCs.** Inspect UI accessibility hierarchies (`cradle ui`), capture PNG/JPEG/WebP or cropped/resized screenshots (`cradle shot`), inject taps, swipes, text, and keys (`tap`, `swipe`, `type`, `key`), open URLs, and launch apps (`launch`). Every command supports `--json`, `--dry-run`, structured JSON errors (`NotFound`, `Ambiguous`, `BusyOwner`, `RouteConflict`, `Unsupported`), busy-owner and port-conflict guards, and `cradle doctor --json` (including Hydraulics daemon and mux health).
- **Built-in QR wireless pairing.** Zero-dependency ISO/IEC 18004 QR generator (`cradle pair` in the terminal or **Pair phone** in `cradle-gui`). Scan from Android **Developer options -> Wireless debugging -> Pair device with QR code** to pair and auto-connect.
- **Native GPU desktop app.** Monochrome dark UI built on Blood `pkg/ui` (Metal + AppKit on macOS, Wayland/X11 + `wgpu-native` Vulkan on Linux) with GPU vector icons, spring selection highlight, morphing device portrait, inline deep-link opener, bottom logs drawer, and background discovery on startup.

## Wireless QR pairing

Press `⌘P` (`Ctrl+P` on Linux) or run `cradle pair` in a terminal to pair an Android phone over Wi-Fi without typing IP addresses or pairing codes.

<p align="center">
  <img src="docs/assets/cradle-mac-qr.png" alt="Cradle QR wireless debugging pairing panel on macOS" width="900">
</p>

## Agent-friendly CLI & MCP server

Coding agents can connect over stdio MCP or invoke the JSON CLI with deterministic outputs, dry-run previews, and owner-guard protection:

```bash
# Run the native MCP stdio server (read-only by default; add --allow-control for input/app mutations)
cradle mcp --peer mac

# Check installed tools, Hydraulics daemon/mux health, and SSH peer reachability
cradle doctor --json

# List deduplicated physical devices and their available transports
cradle list --peer mac --json

# Capture a hardware-scaled WebP or cropped JPEG screenshot
cradle shot pixel --format webp --max-size 1024 --out screen.webp --json

# Dump compact UI hierarchy (@eN refs + snapshot tag) and act with if_tag
cradle ui pixel --compact --json
cradle act pixel tap --ref @e1 --dry-run --json

# Environment controls, virtual displays, Perfetto traces, and human holds
cradle control pixel list --json
cradle control pixel theme --mode dark --json
cradle display pixel create --width 1080 --height 1920 --dpi 420 --json
cradle trace pixel --out /tmp/ui.perfetto-trace --preset ui --duration-ms 5000 --json
cradle takeover pixel --ttl-sec 1800 --json
cradle holds --json
cradle handback pixel --json
```

When any `--json` command fails, Cradle exits non-zero and writes a structured error envelope to stdout:

```json
{"ok":false,"error_kind":"NotFound","message":"no target matching 'pixel-99'"}
```

### Managed Custody Mode (`swd`)

When an Android device or emulator is leased exclusively through `swd`, run Cradle in managed custody mode so the agent only sees and operates on the single leased target:

```bash
# Open an exclusive Boat-backed managed session (or --local <serial> for a local/VPN emulator)
sw mobile session open --target <instance/machine> --caps observe,control,app_lifecycle,open_action \
  --allow-package com.example.app --allow-open-prefix https://staging.example.test/
sw mobile session open --local emulator-5554 --caps observe

# Start cradle mcp bound to the managed session socket (or set SW_MOBILE_SESSION_SOCKET=<PATH>)
# Add --allow-control only when the swd lease grants mutating capabilities
cradle mcp --sw-session-socket <PATH>
cradle mcp --allow-control --sw-session-socket <PATH>

# Revoke the session and release the exclusive Device lease when done
sw mobile session revoke <session-id>
```

- **Parameter convention:** Device-targeted managed tools take `"target"` (not `"device"`). `list_devices` requires no arguments (does not accept `"target"`) and returns the leased target's ID in `devices[0].id` (for example `local:emulator-5554`).
- **Security guarantees:**
  - **Single-device isolation:** `list_devices` returns only the leased target; `fleet_run` is disabled and cross-target calls fail with `TargetNotAuthorized`.
  - **Capability & allowlist gating:** `tools/list` matches `tools/call` policy and `swd`: `observe` gates `device_info`, `get_logs`, and `app_state`; `control` gates `tap`, `swipe`, `type_text`, and `press_key`; `app_lifecycle` (with non-empty `allowed_packages`) independently gates `launch_app`; `open_action` (with non-empty `allowed_open_prefixes`) independently gates `open_url`. Live mutating calls also require local `--allow-control` (without `--allow-control`, authorised mutations return `ControlDisabled` while `dry_run: true` remains permitted). Direct `tools/call` requests missing required capabilities or allowlist matches remain fail-closed (`PolicyBlocked`).
  - **Dry-run previews:** Pass `dry_run: true` to preview mutations without executing them on the device.
  - **No ambient fallback:** Managed mode disables `hydraulics-mux` auto-start and never falls back to ambient local `adb` or `hydraulics`.

### Full command reference

```bash
cradle                                  # Interactive TUI picker
cradle init [--force] [--json]          # Create ~/.config/cradle/config.toml
cradle doctor [--peer mac] [--json]     # Check tools, Hydraulics mux/daemon, and SSH peers
cradle list [--peer mac] [--raw] [--json]
cradle describe <device> [--route wifi] [--json]
cradle mirror <device> [--route usb] [--new-display] [--dry-run] [--json]
cradle boot <device> [--dry-run] [--json]
cradle pair                             # Terminal QR code for Android Wireless Debugging
cradle pair <host:port> <code>          # Manual 6-digit pairing code
cradle connect <host:port>              # Connect wireless ADB endpoint
cradle open <device> <url> [--force] [--dry-run] [--json]
cradle routes <device> [--json]
cradle forward <device> [port ...] [--force] [--dry-run] [--json]
cradle debug <device> [--force] [--dry-run] [--json]
cradle logs <device> [--lines 100] [--app FILTER] [--follow]
cradle shot <device> [--out PATH] [--format png|jpeg|webp] [--max-size N] [--crop X,Y,W,H] [--to-shelf] [--json]
cradle mcp [--peer HOST ...] [--allow-control] [--no-mux] [--shot-dir DIR]
cradle ui <device> [--compact] [--diff FILE] [--route R] [--peer HOST] [--no-mux] [--json]
cradle act <device> <tap|long-press|fill|scroll-to> [selector flags...] [--force] [--dry-run] [--json]
cradle wait <device> <for|idle|change> [--timeout-ms N] [--quiet-ms N] [selector flags...] [--json]
cradle batch <device> (--file PATH | --steps JSON) [--capture-on-error] [--timeout-ms N] [--force] [--dry-run] [--json]
cradle tap <device> <x> <y> [--force] [--dry-run] [--json]
cradle swipe <device> <x1> <y1> <x2> <y2> [duration_ms] [--force] [--dry-run] [--json]
cradle type <device> <text> [--force] [--dry-run] [--json]
cradle key <device> <key> [--force] [--dry-run] [--json]
cradle launch <device> <package> [--force-stop] [--force] [--dry-run] [--json]
cradle control <device> <action> [flags] [--force] [--dry-run] [--no-mux] [--json]
cradle display <device> <create|list|destroy> [--width W] [--height H] [--dpi D] [--ttl-ms MS] [--lease-id ID | --display-id N] [--owner S] [--force] [--no-mux] [--json]
cradle trace <device> --out PATH [--preset ui|full] [--duration-ms MS] [--buffer-kb KB] [--no-mux] [--json]
cradle takeover <device> [--ttl-sec N] [--reason S] [--route R] [--peer HOST] [--json]
cradle handback <device> [--route R] [--peer HOST] [--json]
cradle holds [--json]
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

- [Blood](https://github.com/anomalyco/blood) `0.0.28` (`~/.blood/bin/blood`)
- Standard platform tools as needed: `adb`, [`hydraulics`](https://github.com/fairly-certain/hydraulics), Android `emulator`, Xcode `xcrun` (macOS)
- Linux desktop GUI builds also need `libfreetype-dev`, `libharfbuzz-dev`, `libfontconfig-dev`, `libxcb1-dev`, `libxcb-randr0-dev`, `libwayland-dev`, `libxkbcommon-dev`, and `wgpu-native` v29 in `/usr/local`. macOS links only against built-in Apple frameworks.

### Build and install

```bash
git clone https://github.com/fairly-certain/cradle.git
cd cradle
blood pkg fetch
make check    # blood check --all-errors, blood lint, test-scripts, cached --dev blood test
make pre-push # full release gate: typecheck, lint, test-scripts, test-release, build-all-dist
make install  # builds --opt 3 --lto thin dist binaries and installs to ~/.local/bin
cradle init   # creates ~/.config/cradle/config.toml
cradle doctor # verifies installed tools, Hydraulics, and SSH peers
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
| `pkg/core` (`cradle_core`) | Pure (`needs {}`) target and device models, multi-transport deduplication, TOML config, fuzzy matching, ISO/IEC 18004 QR v3-L encoder, MCP JSON-RPC protocol parsing, and safety guards |
| `pkg/providers` (`cradle_providers`) | Effect-typed adapters (`Runner`, `Runner.Live`, `Runner.Worker`) for `adb`, `hydraulics`, `emulator`, `xcrun`, `sw`, SSH peers, `doctor`, MCP server dispatch, and optional external CLIs |
| `cmd/cradle` | JSON-first CLI, `cradle mcp` stdio server, and `pkg/tui` interactive picker |
| `cmd/cradle-gui` | Native GPU desktop launcher built on Blood `pkg/ui` |

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md). All contributions must pass `make check` with zero lint findings.

## Licence

Licensed under the [Apache License, Version 2.0](LICENSE).
