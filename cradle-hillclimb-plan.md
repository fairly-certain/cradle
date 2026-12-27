# Cradle Hill-Climbing Plan — Blood 0.0.25 Cleanup, Sub-25 ms Parallel Discovery, Zero-Spawn Mux IPC, Typed MCP Resources & Native Wayland GUI

## Measured Baselines & Real Bottlenecks (Blood 0.0.25)

Live profiling on Linux (`actuallymaybe-linux`) and Apple Silicon Mac (`ssh mac`, physical Android 14 USB connected) with Blood `0.0.25` exposes five concrete bottlenecks in Cradle (`cradle`, `cradle-gui`, `cradle mcp`):

| Operation | Measured Baseline | Root Cause in Code |
|---|---:|---|
| `cradle list --json` (full config, peer `mac` + `sw`) | **`853.5 ms` cold / `204.81 ms` warm p50** | [providers.blood:281-385](pkg/providers/providers.blood) runs every discovery probe serially in one thread (`adb` `3.55 ms` + `mdns` `3.41 ms` + `emulator` `15.60 ms` + `sw` `28.53 ms` + `ssh mac` `171.52 ms`). Inside the Mac probe, `xcrun devicectl list devices` alone takes **`159.87 ms`** (93% of peer time) vs `16.45 ms` for Mac `adb devices -l`. |
| `cradle doctor --json` (full config) | **`354.5 ms` cold / `215.54 ms` warm p50** | [providers.blood:558](pkg/providers/providers.blood) probes 10 tools and all SSH peers sequentially instead of fanning out concurrently. |
| `cradle mcp` tool overhead vs `hydraulics-mux` | **`+5 to +25 ms` per tool call** (`9.48 ms` vs `3.51 ms` `ui --compact`, `45.14 ms` vs `20.18 ms` `logcat`) | Every RPC handler in [providers.blood](pkg/providers/providers.blood) spawns a fresh `hydraulics` OS subprocess via `Runner.run("hydraulics", ...)` even when `hydraulics-mux` (`mux.sock`) is already listening locally. |
| `cradle mirror --peer mac` dispatch (`exec_ms`) | **`210.43 ms`** (`869.99 ms` first frame) | Sequential target discovery + SSH peer probe + separate `hydraulics --peer mac` SSH tunnel setup. |
| `cradle-gui` Linux startup & XWayland workaround | Duplicate local scan on launch + `unset WAYLAND_DISPLAY` in desktop entry | [cmd/cradle-gui/main.blood:737-746](cmd/cradle-gui/main.blood) runs `discover_local_android()` and then throws away the prefetched result by calling `discover_all_with()` from scratch; [Makefile](Makefile) still forces XWayland via `unset WAYLAND_DISPLAY` in `cradle-gui.desktop`. |
| Pure core microbenchmarks & MCP schema drift | `0` `blood bench` targets; `149 KB` hand-written JSON schemas in `pkg/core/mcp.blood` | No `pub fn bench_*` benchmarks, no `--pgo`, no MCP Resources/push subscriptions, and Android-only semantic/wait/batch/bundle-failure MCP tools (iOS simulators & `ios-pilot` lack parity). |

---

## Hard Invariants

- **Pure core (`pkg/core`, `cradle_core`):** `needs {}` only (zero filesystem, process, network, or clock calls).
- **Effect-typed providers (`pkg/providers`, `cradle_providers`):** All host I/O behind `service Runner` (keep `Runner.Live` and worker-safe `Runner.Worker` in sync; `FakeRunner` tests remain 100% deterministic with zero real subprocesses).
- **Apache-2.0 clean-room boundary:** Never link, embed, or vendor GPL libraries (`ios-pilot` / `pymobiledevice3` remain optional external subprocesses only).
- **Security & safety guards:** Never shell-interpolate untrusted serials/URLs/peer names, preserve owner-guard (`--force`/`--dry-run`) and managed-session policy checks on every mutating tool, fail closed on ambiguous dispatch (`dispatched: true|false`), and keep `0` `blood lint` findings.
- **Verification gate:** `make check` (`blood check --all-errors`, `blood lint`, `blood test --release`) + green Linux and macOS CI (including `cradle-gui` on Linux!).

---

## Phase 0: Linux GUI CI, `blood bench` Microbenchmark Suite & PGO Baseline

### Scope
1. **Already landed in Blood `0.0.25` upgrade:** `workspace.blood`, `package.lock`, `motion.*` migration, CI `v0.0.25`, and removal of `scripts/blood-cc-linux.sh` (`anomalyco/blood#229` fixed by Blood `#6534`).
2. **Enable `cradle-gui` on Linux CI (optional Wayland/wgpu runner check):**
   - Extend `.github/workflows/ci.yml` on Linux to run `blood test --release` across `cradle_gui` (or headless GUI checks where system `wgpu-native` is available).
3. **Add `cradle_core` `blood bench` microbenchmark suite & `cradle-bench` harness:**
   - Add pure `pub fn bench_*` targets covering `parse_adb_devices`, `parse_devicectl_table`, `group_devices`, `resolve_target_with_route`, `parse_mcp_request`, `format_mcp_tools_list_result`, `validate_replay_flow_json`, and `qr` generation.
   - Adopt zero-copy `std.text.into_bytes` where hot serializers copy owned strings to bytes, and test `--pgo` on `cradle` + `cradle-gui`.

### Testable Outcomes
- `make check && make build-all` stays green on stock Blood `0.0.25` on both Linux and macOS with `0` lint findings.
- Baseline `blood bench --save cradle-v025` and CLI latency rows recorded in a committed benchmark ledger.

---

## Phase 1: Parallel Discovery & Zero-Spawn Local Probes (`205-854 ms` -> `< 25 ms` Local / `< 60 ms` Full)

### Scope
1. **Zero-spawn local Android & AVD discovery (`providers.blood` + `runner.blood`):**
   - Query local ADB daemon directly over TCP `127.0.0.1:5037` (`host:devices-l` and `host:mdns:services`, matching Hydraulics' pure ADB framing) instead of spawning `adb devices -l` (`3.55 ms`) and `adb mdns services` (`3.41 ms`) -> drops local ADB discovery to **`< 0.5 ms`**, with clean fallback to `adb` CLI if custom socket/env is set.
   - Discover stopped local AVDs directly by reading `$ANDROID_AVD_HOME` / `~/.android/avd/*.ini` via `Runner` filesystem ops instead of spawning the `15.60 ms` Qt/C++ `emulator -list-avds` binary -> drops AVD discovery to **`< 0.2 ms`**.
2. **Concurrent fan-out in `discover_all` and `run_doctor`:**
   - Run local Android, local iOS (macOS only; skip `xcrun` spawn on Linux!), Somewhere (`sw`), and each configured SSH peer concurrently via bounded `std.tasks.PoolTasks` workers (`scope { fork }`), collecting results deterministically in config order so slug numbering (`assign_unique_slugs`) stays 100% deterministic!
   - Parallelise `run_doctor` tool probes and SSH peer reachability checks -> cuts `cradle doctor --json` from **`215.54 ms`** to **`<= 45 ms`** (bounded by the single slowest probe, not the sum of 11 probes).
3. **Eliminate the `160 ms` `xcrun devicectl` bottleneck on Android-focused flows & progressive GUI discovery:**
   - Route Android peer discovery through `hydraulics-mux` / fast `adb` peer probe (`~10-20 ms`) separately from macOS CoreDevice `xcrun devicectl list devices` (`159.87 ms`) and `simctl` (`366.71 ms`).
   - Add a short-lived private `0600` peer-iOS discovery cache (e.g. `10 s` TTL, bypassed by `--fresh`) so repeated `cradle list` / `cradle mcp` `list_devices` calls return immediately without re-running `devicectl` every turn.
   - Fix [cmd/cradle-gui/main.blood:737-746](cmd/cradle-gui/main.blood) so the startup background job passes `PrefetchedLocalAdb` into `discover_all_with_prefetched_local_adb` instead of scanning local ADB twice, and streams peer Android devices into the UI before slow iOS CoreDevice finishes.

### Testable Outcomes
- `cradle list --json` (local Android + AVDs, no slow peer iOS): **`<= 10 ms` p50**.
- `cradle list --json` (full config with warm peer `mac` + `sw`): **`<= 65 ms` p50** (and **`<= 25 ms`** with warm iOS cache), down from `204.81 ms` warm / `853.5 ms` cold.
- `cradle doctor --json` (full config): **`<= 45 ms` p50**, down from `215.54 ms` warm / `354.5 ms` cold.
- `FakeRunner` determinism tests prove identical `devices[]` ordering and slug assignment under parallel fan-out.

---

## Phase 2: In-Process `hydraulics-mux` Client in Cradle CLI & MCP (Zero Subprocess Spawns!)

### Scope
1. **Direct `mux.sock` client inside `pkg/providers` (`hydraulics_mux_client.blood`):**
   - Implement a pure-core encoder/decoder in `pkg/core/hydraulics_ipc.blood` for `hydraulics-mux` JSON-lines requests/responses (`device_info`, `ui`, `shot`, `act`, `wait`, `batch`, `input`, `open_url`, `launch`, `logcat`, `app_state`, `replay`).
   - Send requests directly over `<sessions_dir>/mux.sock` via `Runner.unix_roundtrip_bounded` (honouring unique top-level JSON key checks, `dispatched: true|false` fail-closed semantics, and `--no-mux` fallback to `hydraulics` subprocess only on pre-dispatch `.Unavailable`).
   - Reuse warm peer tunnel ports exposed by `hydraulics-mux` `status` (`peer_tunnels: [{peer, port, idle_ms}]`) for zero-SSH peer Android discovery (`host:devices-l` / `host:mdns:services` over `127.0.0.1:<port>`, with transparent SSH fallback), while all peer RPCs (`device-info`, `ui`, `shot`, `act`, `wait`, `batch`, `input`, `open`, `launch`, `logcat`, `app-state`, `replay`) reuse the mux daemon's pooled peer tunnels directly over `mux.sock`. Note: `hydraulics mirror --peer <host>` still spawns its own mirror streaming window process because Hydraulics does not expose a `--peer-adb-port` CLI override.
2. **Batch & Fleet acceleration:**
   - `cradle fleet` dispatches directly over `mux.sock` per worker instead of spawning N `hydraulics` processes, cutting 2-target `fleet device-info` (`234.18 ms`) down toward the slowest single target (`~40-60 ms`).

### Testable Outcomes
- `cradle mcp` overhead over raw `hydraulics-mux` drops from `5-25 ms` to **`<= 0.5 ms`**:
  - `cradle mcp` `ui_tree` (`--compact`, emulator): **`<= 4.5 ms`** (down from `9.48 ms`)
  - `cradle mcp` `get_logs` (50 lines): **`<= 22 ms`** (down from `45.14 ms`)
  - `cradle mcp` `app_state`: **`<= 50 ms`** (down from `59.09 ms`)
- `cradle mirror --peer mac` `exec_ms`: **`<= 30 ms`** (down from `210.43 ms`).
- Regression tests prove zero `hydraulics` subprocess spawns when `mux.sock` is live and strict fail-closed handling (zero fallback) on ambiguous post-dispatch socket errors.

---

## Phase 3: Blood `0.0.25` Typed MCP (`std.JsonSchema`), Live Resources & Android/iOS Parity

### Scope
1. **Typed MCP schemas & live MCP Resources (`pkg/core/mcp.blood` + `pkg/providers/mcp_server.blood`):**
   - Migrate hand-maintained JSON tool parameter schemas in `pkg/core/mcp.blood` to Blood `0.0.25`'s `std.JsonSchema` (evaluating `pkg/mcp` compatibility while preserving Cradle's strict duplicate-key rejection, managed-session scoping, and owner-guard policy layer).
   - Expose read-only MCP Resources (`device://<slug>/info`, `device://<slug>/ui`, `device://<slug>/screenshot`, `device://<slug>/logs`) and subscribe to Hydraulics v4 `HYD1_STREAM_EVENTS` to emit MCP `notifications/resources/updated` on activity/crash transitions (zero agent polling).
2. **Unified Android + iOS Agent Experience in `cradle mcp`:**
   - Extend `bundle_failure`, `screenshot --diff-against` (reusing platform-agnostic RGBA RGB-only diff pipeline), `get_logs`, `open_url`, and `launch_app` across Android, iOS simulators (`xcrun simctl`), and physical iOS (`ios-pilot` external CLI, preserving Apache-2.0 clean-room boundary).
   - Return structured capability metadata per device in `list_devices` so coding agents know upfront which tools are available on each Android or iOS target without trial-and-error failures.

| Capability | Android (`hydraulics` / `mux`) | iOS Simulator (`xcrun simctl`) | Physical iOS (`ios-pilot` CLI) |
|---|---|---|---|
| `device_info` | Yes (daemon / fallback) | Yes (`cradle-describe`) | Yes (`cradle-describe`; `ios-pilot info` via `logs`) |
| `ui_tree` / `--compact` / `--diff` | Yes | No | No |
| `screenshot` (PNG) | Yes | Yes (`simctl io screenshot -`) | Yes (`ios-pilot shot`, UDID verified; local `pymobiledevice3` fallback) |
| `screenshot --diff-against` | Yes | Yes (RGB-only, pre-read baseline, atomic staging) | Yes (RGB-only, pre-read baseline, atomic staging) |
| `screenshot --format`/`--max-size`/`--crop`/`--annotate`/`--node` | Yes | No (`Unsupported`) | No (`Unsupported`) |
| `tap` / `type` / `key` | Yes | No | Yes (`ios-pilot`, UDID verified; printable ASCII + `--` separator for `type`) |
| `open_url` | Yes | Yes (`simctl openurl`, RFC 3986 validated) | No (`Unsupported`) |
| `launch_app` / `force_stop` | Yes | Yes (`simctl terminate` + `launch`; dry-run previews both) | Yes (`ios-pilot launch [--kill]`, UDID verified) |
| `get_logs` | Yes (all buffers, level, pid, tag, since_ms) | Yes (`main` buffer only; `since_ms`, `pid`, `level`, compact filter, caller timeout) | No (`Unsupported`; `cradle logs` returns `ios-pilot info` / `devicectl` details) |
| `bundle_failure` | Yes (atomic whole-dir staging; UI, shot, logcat, app_state, optional ring) | Yes (atomic whole-dir staging; shot, `simctl_logs.json`, `device_info.json`; UI degraded, ring skipped) | Yes (atomic whole-dir staging, UDID verified; shot, `device_info.json` with `info` + `telemetry --samples 1`; UI & logs degraded, ring skipped) |
| MCP Resources (`resources/list` & `read`) | Yes (`info`, `ui`, `screenshot`, `logs`; managed mode: `info` & `logs` only via `device://managed/<encoded>/...`) | Yes (`info`, `screenshot`, `logs`) | Yes (`info`, `screenshot`) |
| MCP `resources/subscribe` push | Yes (standalone Android with mux enabled; bounded exponential reconnect) | No (`Unsupported`) | No (`Unsupported`) |

### Testable Outcomes
- All 20+ MCP tool schemas generated/verified via `std.JsonSchema` with zero manual schema drift and full round-trip contract tests.
- MCP Resource reads and push update notifications verified over loopback Unix sockets in `providers_tests.blood`.
- `cradle mcp` `bundle_failure` and `screenshot --diff-against` work on both Android devices and macOS iOS simulators.

---

## Phase 4: `cradle-gui` Native Wayland Polish, Zero-Spinner UX & Desktop Performance

### Scope
1. **Native Wayland on Linux (`pkg/ui` on Blood `0.0.25`):**
   - Test `cradle-gui` natively on Linux Wayland without `unset WAYLAND_DISPLAY` (checking title bar / CSD close, minimise, maximise, drag, resize, HiDPI scaling, icon, and `StartupWMClass` on Blood `0.0.25`'s updated `pkg/ui`).
   - Drop the `unset WAYLAND_DISPLAY` XWayland workaround in `Makefile` once native Wayland CSD/drag/resize/icon behaviour passes live visual verification.
2. **Zero-spinner startup & live push telemetry:**
   - Combine Phase 1 progressive discovery (instant `< 10 ms` local Android + AVD paint) with `hydraulics-mux` `HYD1_STREAM_EVENTS` so device attach/detach, live mirror FPS/bitrate badges, and remote peer state update reactively with minimal background wakeups.
   - Profile `cradle-gui` frame time, RSS, and `--headless-check` (`16.89 ms` Linux / `134.89 ms` macOS) with Blood `0.0.25` `blood profile --alloc` and eliminate avoidable per-frame clones/allocations in `draw_gui`.

### Testable Outcomes
- Linux `cradle-gui` renders initial local devices in **`< 100 ms`** wall time (zero multi-second startup spinner), with working window controls, drag/resize, and taskbar icon.
- `cradle-gui --headless-check` improves on both Linux and macOS, with steady-state idle CPU near `0%` and matching Linux + Apple Silicon Mac installs.
- Independent **Astra (`gpt-6.3-astra`)** review after each phase -> **`APPROVE`** and green Linux + macOS CI.

---

## What's Next

1. Execute **Phase 0** (`blood bench` microbenchmark suite, zero-copy `std.text.into_bytes` audit, `--pgo` measurement, and committed Cradle benchmark ledger).
2. Execute **Phase 1** (zero-spawn local ADB/AVD + parallel discovery + `devicectl` isolation) for the fastest immediate UX win across `cradle list`, `cradle doctor`, and `cradle-gui`.
3. Execute **Phase 2** (in-process `hydraulics-mux` socket client) so `cradle mcp` and `cradle` CLI match raw `hydraulics-mux` speed (`< 4.5 ms` `ui`, `< 22 ms` `logcat`), then proceed to **Phases 3 and 4** in lockstep with Hydraulics v4.
