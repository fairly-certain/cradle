# Cradle — Agent Instructions

## Repository invariants

- **Pure core (`pkg/core`, `cradle_core`):** `needs {}` only (zero filesystem, process, network, or clock calls). Owns target/device models, multi-transport hardware deduplication (`group_devices`, `resolve_target_with_route`), config parsing (`hydraulics_args`, with `scrcpy_args` alias), QR v3-L encoding, `hydraulics` session and `doctor --json` parsing/matching, and safety guards (`check_owner_guard`, `check_capability`, `find_route_conflict`).
- **Effect-typed providers (`pkg/providers`, `cradle_providers`):** All host commands go through `service Runner`. Invokes Hydraulics v2 subcommands (`mirror`, `sessions --json`, `focus <serial>`, `doctor --json`, plus daemon RPCs). Keep `Runner.Live` and worker-safe `Runner.Worker` (no `std.sys.Env`) in sync so background `fork` discovery works cleanly and tests swap in `FakeRunner` with zero real subprocesses.
- **Clean-room licence boundary:** Cradle is Apache-2.0. Never link, embed, or vendor GPL tools (such as `pymobiledevice3` or `ios-pilot`). Invoke them strictly as optional external subprocesses on `PATH` when present.
- **Subprocess safety:** Never shell-interpolate untrusted serials, URLs, or peer names into `sh -c` strings. Pass remote SSH arguments through `posix_single_quote` / `join_ssh_argv` and check every subprocess exit code explicitly.
- **Mandatory gate before committing:** Run `make check` (`hygiene`, `blood check --all-errors`, `blood lint`, `test-scripts`, cached `--dev` `blood test`). Run `make pre-push` for the full release gate (`hygiene`, `typecheck`, `lint`, `test-scripts`, `test-release`, `build-all-dist`). Keep `blood lint` at **0 findings** and `make hygiene` at **0 findings**.
- **Test tagging for verdict caching:** Put `@tag("fuzz")` on every `(seed: u64)` test and `@tag("uncached")` on every test that uses (directly or via intra-package helpers) an `extern service` (such as `RenameNoClobberSys`), `std.os.Libc`, `std.sys.Host`, `std.perf.now_ns`, or `fork {`. Enforced statically by `scripts/check-dev-hygiene.py`.

## Dev-loop targets

- `make hygiene` runs the `<100 ms` static dev-hygiene gate (`python3 scripts/check-dev-hygiene.py`, with `--self-test` run under `make test-scripts`). Wired into `fast`, `smoke`, `check`, `pre-push`, and CI.
- `make fast` runs `check-tier.sh fast`: dev hygiene plus `check` and `blood test --dev --skip-tag fuzz,uncached` on changed packages only (no lint, no dependants; keeps pure/unit test coverage on every package while skipping slow live-host/fork/FFI tests). Pass `PLAN=1` to preview commands without executing, and `BASE=HEAD` to diff only the working tree (ignoring committed branch edits).
- `make smoke` runs `check-tier.sh smoke`: dev hygiene plus `check`, `blood lint`, and full non-skipped `blood test --dev` on changed packages plus direct/transitive dependants. Set `CRADLE_SKIP_GUI_TESTS=1` to skip only `cradle_gui` tests on headless hosts without `wgpu-native`.
- `make check` runs `hygiene`, `typecheck`, `lint`, `test-scripts`, and full cached `--dev` `blood test` (never skips `fuzz` or `uncached`).
- `make build-dev` / `make build-gui-dev` / `make build-all-dev` build `--dev` binaries for fast iteration. `make build` / `make build-gui` / `make build-all` build `--release --opt $(BLOOD_OPT) --lto $(BLOOD_LTO)` (defaults `BLOOD_OPT=2`, `BLOOD_LTO=off`). `make build-dist` / `make build-gui-dist` / `make build-all-dist` build `--release --opt 3 --lto thin` (used by `make install` and `make pre-push`).
- `make test-release` runs `blood test --release`; `make test-vm` runs `blood test --engine vm`.
- `make pre-push` runs `hygiene`, `typecheck`, `lint`, `test-scripts`, `test-release`, and `build-all-dist`.
- Set `BLOOD_DAEMON=1` to reuse the persistent Blood daemon, managed with `make daemon-start`, `make daemon-status`, and `make daemon-stop`.

## Agent CLI contracts

- Prefer `--json` on every invocation:
  - `cradle doctor --json` checks installed host tools and configured SSH peers in one call.
  - `cradle list --json` returns `{ "devices": [...], "targets": [...], "warnings": [...] }`. Use `devices[]` for deduplicated one-row-per-phone views and `routes[]` to inspect available transports.
  - Pass `--route usb|wifi|local|<peer>` to select a specific transport on a multi-route device.
  - Pass `--dry-run --json` before mutating actions to inspect the exact argv Cradle will run.
- Failed `--json` calls emit `{"ok":false,"error_kind":"...","message":"..."}` on stdout and exit non-zero (`NotFound`, `Ambiguous`, `BusyOwner`, `HumanHoldActive`, `RouteConflict`, `Unsupported`, `NotInstalled`, `TimedOut`, `CommandFailed`, `ExecFailed`, `InvalidArgs`).
- Mutating CLI commands (`tap`, `swipe`, `type`, `key`, `open`, `launch`, `act`, `batch`, `replay`, `debug`, mutating `control`, mutating `display`) enforce active human holds (`HumanHoldActive`) unless `--force` is passed.
- **MCP agent loop (`cradle mcp`):** 21 consolidated annotated tools (`act` defaults to `observe: true`, `wait_for` includes `idle`/`change`, Android `ui_tree` defaults to `compact: true` with `previous_tag`, plus `device_control`, `virtual_display` with `<slug>+d<N>` targets, and `capture_trace`). Unlisted aliases `act_and_observe`, `wait_idle`, and `wait_change` stay accepted. Standalone read-only servers omit always-mutating tools from `tools/list`. MCP schemas omit `force`; mutating `fleet_run` replays require `--allow-control` plus explicit `sessions` pins from `preflight: true`.
- Never pass `--force` to override `BusyOwner`, `HumanHoldActive`, or `RouteConflict` without user approval.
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
