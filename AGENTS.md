# Cradle — Agent Instructions

## Repository invariants

- **Pure core (`pkg/core`, `cradle_core`):** `needs {}` only (zero filesystem, process, network, or clock calls). Owns target/device models, multi-transport hardware deduplication (`group_devices`, `resolve_target_with_route`), config parsing (`hydraulics_args`, with `scrcpy_args` alias), QR v3-L encoding, `hydraulics` session and `doctor --json` parsing/matching, and safety guards (`check_owner_guard`, `check_capability`, `find_route_conflict`).
- **Effect-typed providers (`pkg/providers`, `cradle_providers`):** All host commands go through `service Runner`. Invokes Hydraulics v2 subcommands (`mirror`, `sessions --json`, `focus <serial>`, `doctor --json`, plus daemon RPCs). Keep `Runner.Live` and worker-safe `Runner.Worker` (no `std.sys.Env`) in sync so background `fork` discovery works cleanly and tests swap in `FakeRunner` with zero real subprocesses.
- **Clean-room licence boundary:** Cradle is Apache-2.0. Never link, embed, or vendor GPL tools (such as `pymobiledevice3` or `ios-pilot`). Invoke them strictly as optional external subprocesses on `PATH` when present.
- **Subprocess safety:** Never shell-interpolate untrusted serials, URLs, or peer names into `sh -c` strings. Pass remote SSH arguments through `posix_single_quote` / `join_ssh_argv` and check every subprocess exit code explicitly.
- **Mandatory gate before committing:** Run `make check` (`blood check --all-errors`, `blood lint`, `blood test --release`). Keep `blood lint` at **0 findings**.
  - On Linux, `Makefile` automatically sets `BLOOD_CC=./scripts/blood-cc-linux.sh` to work around upstream `anomalyco/blood#229` (`-fno-gnu-inline-asm` vs `pkg/ui`'s `UI_LINUX_DEP_LIB`). Remove that script once Blood fixes `#229`.

## Agent CLI contracts

- Prefer `--json` on every invocation:
  - `cradle doctor --json` checks installed host tools and configured SSH peers in one call.
  - `cradle list --json` returns `{ "devices": [...], "targets": [...], "warnings": [...] }`. Use `devices[]` for deduplicated one-row-per-phone views and `routes[]` to inspect available transports.
  - Pass `--route usb|wifi|local|<peer>` to select a specific transport on a multi-route device.
  - Pass `--dry-run --json` before mutating actions to inspect the exact argv Cradle will run.
- Failed `--json` calls emit `{"ok":false,"error_kind":"...","message":"..."}` on stdout and exit non-zero (`NotFound`, `Ambiguous`, `BusyOwner`, `RouteConflict`, `Unsupported`, `NotInstalled`, `TimedOut`, `CommandFailed`, `ExecFailed`, `InvalidArgs`).
- Never pass `--force` to override `BusyOwner` or `RouteConflict` without user approval.
- Never commit private device serials, client names, or personal config values into tests or docs.
