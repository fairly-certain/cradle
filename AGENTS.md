# Cradle — Agent Instructions

## Repository invariants

- **Pure core (`pkg/core`, `cradle_core`):** `needs {}` only (zero filesystem, process, network, or clock calls). Owns target/device models, multi-transport hardware deduplication (`group_devices`, `resolve_target_with_route`), config parsing (`hydraulics_args`, with `scrcpy_args` alias), QR v3-L encoding, `hydraulics` session and `doctor --json` parsing/matching, and safety guards (`check_owner_guard`, `check_capability`, `find_route_conflict`).
- **Effect-typed providers (`pkg/providers`, `cradle_providers`):** All host commands go through `service Runner`. Invokes Hydraulics v2 subcommands (`mirror`, `sessions --json`, `focus <serial>`, `doctor --json`, plus daemon RPCs). Keep `Runner.Live` and worker-safe `Runner.Worker` (no `std.sys.Env`) in sync so background `fork` discovery works cleanly and tests swap in `FakeRunner` with zero real subprocesses.
- **Clean-room licence boundary:** Cradle is Apache-2.0. Never link, embed, or vendor GPL tools (such as `pymobiledevice3` or `ios-pilot`). Invoke them strictly as optional external subprocesses on `PATH` when present.
- **Subprocess safety:** Never shell-interpolate untrusted serials, URLs, or peer names into `sh -c` strings. Pass remote SSH arguments through `posix_single_quote` / `join_ssh_argv` and check every subprocess exit code explicitly.
- **Mandatory gate before committing:** Run `make check` (`blood check --all-errors`, `blood lint`, `blood test --release`). Keep `blood lint` at **0 findings**.

## Agent CLI contracts

- Prefer `--json` on every invocation:
  - `cradle doctor --json` checks installed host tools and configured SSH peers in one call.
  - `cradle list --json` returns `{ "devices": [...], "targets": [...], "warnings": [...] }`. Use `devices[]` for deduplicated one-row-per-phone views and `routes[]` to inspect available transports.
  - Pass `--route usb|wifi|local|<peer>` to select a specific transport on a multi-route device.
  - Pass `--dry-run --json` before mutating actions to inspect the exact argv Cradle will run.
- Failed `--json` calls emit `{"ok":false,"error_kind":"...","message":"..."}` on stdout and exit non-zero (`NotFound`, `Ambiguous`, `BusyOwner`, `RouteConflict`, `Unsupported`, `NotInstalled`, `TimedOut`, `CommandFailed`, `ExecFailed`, `InvalidArgs`).
- Never pass `--force` to override `BusyOwner` or `RouteConflict` without user approval.
- Never commit private device serials, client names, or personal config values into tests or docs.

## Managed Custody Mode (`swd`)

- Start managed MCP mode with `cradle mcp --sw-session-socket <PATH>` (or `SW_MOBILE_SESSION_SOCKET=<PATH>`). Add `--allow-control` only when the `swd` lease grants mutating capabilities (`control`, `app_lifecycle`, `open_action`).
- Open leases with `sw mobile session open` (Boat) or `sw mobile session open --local <serial>` (local/VPN emulator), and release them with `sw mobile session revoke <id>`.
- Pass `"target"` (not `"device"`) on every device-targeted tool call. `list_devices` requires no arguments (does not accept `"target"`) and returns the single leased target's ID in `devices[0].id` (e.g. `local:emulator-5554`).
- Security invariants:
  - Single-device isolation (`list_devices` returns only the leased target; `fleet_run` is disabled).
  - Strict capability and allowlist gating matching `swd` and `check_managed_mcp_policy`: `observe` (`device_info`, `get_logs`, `app_state`), `control` (`tap`, `swipe`, `type_text`, `press_key`), `app_lifecycle` + non-empty `allowed_packages` (`launch_app`), and `open_action` + non-empty `allowed_open_prefixes` (`open_url`) are distinct capabilities gated alongside local `--allow-control`. Reflected in MCP `initialize` `instructions` and filtered `tools/list`, with fail-closed `tools/call` enforcement.
  - Side-effect-free `dry_run: true` previews for mutations.
  - Zero fallback to ambient local `adb` or `hydraulics` (`auto_mux` is forced off).
- Use generic examples only (such as `com.example.app` and `https://staging.example.test/`) in docs and tests.
