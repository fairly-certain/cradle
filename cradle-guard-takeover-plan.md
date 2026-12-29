# Cradle Guarded Actions & Human+Agent Takeover Plan

## Goal

Add optimistic UI-state fencing (`if_tag` + monotonic `session`), an event-driven `act_and_observe` MCP tool with strict `dispatched` vs `observation_error` separation, shared human take-over / hand-back holds across CLI, `cradle-gui`, and `cradle mcp` with per-target FIFO serialisation, `fleet_run` `preflight: true` + `sessions` pinning, and `bundle_failure` witness provenance + optional `shelf` hand-off.

## Hard Invariants

1. **750-line file-size ratchet (`scripts/file-size-owed.json`):** Every new `.blood` file is `<= 750` lines; no existing owed file grows past its recorded cap.
2. **Pure core (`pkg/core`, `cradle_core`):** `needs {}` only (zero filesystem, process, network, or clock calls).
3. **Effect-typed providers (`pkg/providers`, `cradle_providers`):** All host I/O behind `service Runner` (`Runner.Live`, `Runner.Worker`, `SharedRunner.Worker` in sync; `FakeRunner` tests 100% deterministic with zero real subprocesses).
4. **Test hygiene (`scripts/check-dev-hygiene.py`):** `@tag("fuzz")` on `(seed: u64)` tests; `@tag("uncached")` on tests touching `extern service`, `std.os.Libc`, `std.sys.Host`, `std.perf.now_ns`, or `fork {`.
5. **Apache-2.0 clean-room boundary & zero shell interpolation** of untrusted inputs.
6. **Agent safety:** Agents cannot release a human hold over MCP (`takeover`/`handback` live exclusively in CLI and `cradle-gui`). Once `act_and_observe` dispatches an action, observation errors never trigger a retry.

## Phases

### Phase 1: Pure Core Guard Model & Schemas (`pkg/core`)
- Add `pkg/core/guard.blood`: `GuardErrorKind`, `McpToolPolicy` + exhaustive `mcp_tool_policy`, `is_complete_ui_tree`, `compute_ui_tree_tag` (canonical 64-bit FNV-1a lowercase 16-hex), `GuardPrecondition`, `ExpectCondition` + `ui_matches_expect`, `HumanHoldRecord` + `HoldStore` parser/formatter/expiry/stale-PID helpers, `WitnessMetadata`, `TargetSessionPin`, and `canonical_hold_key`.
- Add `pkg/core/guard_schemas.blood` (`std.JsonSchema` helpers + `ActAndObserveSchema`, `ExpectSchema`, `WitnessSchema`, `FleetSessionsSchema`) and `pkg/core/mcp_policy_helpers.blood`.
- Wire `session`/`if_tag` into mutating MCP tools, add `ActAndObserve` to `McpToolCall` (21 MCP tools total), add `preflight`/`sessions` to `FleetRun`, and add `witness`/`to_shelf` to `BundleFailure`.
- **Testable outcome:** `pkg/core/guard_tests.blood` passes all pure assertions and schema-parser parity checks.

### Phase 2: Guard Server, Holds Store, FIFO Queue, `act_and_observe`, Fleet Preflight & Bundle Witness (`pkg/providers`)
- Add `Runner.current_pid()` default method wired into `Runner.Live`, `Runner.Worker`, and `SharedRunner.Worker`.
- Add `pkg/providers/guard_server.blood`:
  - Shared `0600` atomic `holds.json` (`CRADLE_HOLDS_PATH` > `$XDG_RUNTIME_DIR/cradle/holds.json` > `$HOME/.cache/cradle/holds.json`) with atomic temp-write + `rename_file_replace`, stale-PID pruning, bounded TTL, and persisted `release_gens`.
  - `McpGuardRegistry` with per-target monotonic `session` tracking (bumping on initial registration, target identity / `boot_id` change, or persisted hold release) and per-target FIFO ticket serialisation.
  - Pre-mutation guard enforcement (`HumanHoldActive` -> `SessionChanged` -> fresh `ui_tree` + `IncompleteSnapshot`/`SnapshotChanged`).
  - `list_devices` enrichment (`session`, `human_hold`, `hold_expires_ms`) and `ui_tree` enrichment (`session`, `tag`).
  - `act_and_observe` handler for both standalone and managed custody modes with strict `dispatched: true` vs `observation_error` non-retry invariant.
  - `fleet_run` `preflight: true` + `sessions` validation across all targets before executing any step.
  - `bundle_failure` witness provenance in `manifest.json` + graceful `to_shelf` hand-off via `Runner`.
- **Testable outcome:** `pkg/providers/guard_tests.blood` passes full Trial 3 lifecycle simulation, FIFO serialisation check, `dispatched: true` + `observation_error` non-retry test, `fleet_run` preflight-before-mutation test, and `bundle_failure` witness + graceful missing-`shelf` test.

### Phase 3: CLI Controls & `cradle-gui` Takeover UX (`cmd/cradle`, `cmd/cradle-gui`)
- Add `cmd/cradle/hold_cli.blood`: `cradle takeover <device> [--ttl-sec N] [--reason S] [--json]`, `cradle handback <device> [--json]`, `cradle holds [--json]`, plus `--backend-ref`/`--route-ref`/`--apk-sha256`/`--boot-id`/`--to-shelf` on `bundle-failure` and `--preflight` on `fleet`.
- Update `cmd/cradle/main.blood` to hold a persistent `McpGuardRegistry` in `run_mcp_stdio_loop_parallel`.
- Add `cmd/cradle-gui/takeover.blood` (`⌘H` / `Ctrl+H` shortcut, inspector Take over / Hand back button, crisp `Held` indicator in device row and inspector matching Cradle's dark monochrome craft) and `cmd/cradle-gui/takeover_tests.blood` using headless `ui.FakeShell`.
- **Testable outcome:** `make check` passes with `0` `blood lint` findings, `0` `make hygiene` findings, all script checks passing, and full `blood test --dev` green.

## What's Next

1. Run independent review against the local commit range before pushing to `main`.
2. Verify live `cradle mcp` + `cradle takeover`/`handback` + `cradle-gui` `⌘H` flow against a local Android emulator.
3. Extend `boot_id` refresh automatically from Hydraulics daemon `device_info` when upstream exposes `boot_id` in standalone mode.
