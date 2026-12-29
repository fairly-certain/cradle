# Cradle Agent DX, Bug Fixes, Hydraulics v5 Bridge & GUI Craft Plan

## Phase 1 — Bugs, Agent DX Core, Hydraulics v5 Bridge & Activity Telemetry

Status: in progress.

### Scope
1. **Three real bug fixes**
   - `act` / `act_and_observe` post-action UI snapshot records via compact `ui_tree` (`peek: false`) so Hydraulics emits a valid fresh `snapshot_id` and records `@eN` refs for chained actions. Pre-action `if_tag` check keeps `peek: true`. On `SnapshotChanged`, Cradle performs a recording compact `ui_tree` read and embeds fresh `ui`, `tag`, and `snapshot_id` directly in the error payload.
   - `cradle-gui` `toggle_gui_hold` claims detached TTL holds (`pid: 0`) so closing the desktop window does not silently drop a human hold.
   - Mutating `cradle` CLI commands (`tap`, `swipe`, `type`, `key`, `open`, `launch`, `act`, `batch`, `replay`, `debug`, mutating `control`, mutating `display`) enforce active holds and fail closed with `HumanHoldActive` (structured JSON under `--json`) unless `--force` is passed.

2. **Agent DX overhaul (`cradle mcp`)**
   - Parse `params.clientInfo.name` on `initialize` (default `"mcp-agent"`) and store in `McpGuardRegistry`.
   - Emit concise single-line standalone `initialize` `instructions` reflecting `--allow-control` vs read-only mode.
   - Omit mutating tools from standalone `tools/list` when `--allow-control` is disabled.
   - Add MCP tool `annotations` (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint` on `open_url`) and rewrite descriptions around *when* to use each tool.
   - Gold defaults: Android `ui_tree` defaults to `compact: true` with optional `previous_tag` forwarding; `expect` supports `text` (exact), `text_contains` (substring), `id` (`resource_id` alias), `desc`, `activity`, `absent_text`; dispatched `act` with unmet `expect` and no `observation_error` returns `isError: false` with `ok: false, dispatched: true, matched: false`; remove `force` from MCP tool schemas and authorise mutating MCP `fleet_run` replay via `--allow-control` + explicit `sessions` pins from `preflight: true`.
   - Structured error recovery metadata (`dispatched`, `retry`, `next`) on MCP tool errors.
   - Maintain private `0600` `agent-activity.json` (`CRADLE_ACTIVITY_PATH`, pruned at 5 minutes) recording `{ client_name, target_id, serial, last_tool, last_ms }` on MCP device tool calls.

3. **Tool consolidation & Hydraulics v5 bridge**
   - Fold `act_and_observe` into `act` (`observe: true` default, optional `expect`, `timeout_ms`, `include_screenshot`, omits `ui` when `changed == false` while returning `tag`, `snapshot_id`, `session`, `dispatched`, `matched`, `changed`). Keep `act_and_observe` as an unlisted alias.
   - Fold `wait_idle` and `wait_change` into `wait_for` (`condition: "present" | "gone" | "enabled" | "focused" | "idle" | "change"`, `quiet_ms`). Keep `wait_idle` and `wait_change` as unlisted aliases.
   - Add `device_control` MCP tool & `cradle control` CLI (mux `"control"` op + subprocess fallback, best-effort `previous` on `clipboard set`, read-only `list` and `clipboard get` permitted without `--allow-control` or under hold). Enrich Android `device_info` with `"controls"`.
   - Add `virtual_display` MCP tool & `cradle display` CLI with `<slug>+d<N>` virtual targets, auto owner `"cradle-mcp-<pid>"`, per-`(target_key, display_id)` FIFO locks while checking holds on the underlying phone, exit cleanup of MCP-owned leases, and `displays` enrichment on `list_devices` when mux is warm.
   - Add `capture_trace` MCP tool & `cradle trace` CLI (passive/non-destructive observability confined to MCP root, mux `"trace_capture"` op + subprocess fallback).
   - Update `README.md`, `AGENTS.md`, and `cradle --help`.

### Testable outcomes
- Two sequential `act` calls chain cleanly using the `@eN` ref, `snapshot_id`, and `tag` returned by the first call.
- `SnapshotChanged` returns `dispatched: false`, `retry: "after_refresh"`, `next`, plus fresh recorded `ui`, `tag`, and `snapshot_id`.
- `cradle-gui` takeover stores `pid: 0` and persists after GUI exit.
- `cradle tap --json` fails with `HumanHoldActive` under an active hold and succeeds after `cradle handback`.
- Standalone `initialize` returns single-line `instructions` matching `--allow-control`; read-only `tools/list` omits mutating tools; every tool carries accurate `annotations`; MCP schemas contain no `force`.
- Unlisted aliases (`act_and_observe`, `wait_idle`, `wait_change`) still parse and execute.
- `device_control`, `virtual_display` (`+dN` routing, independent FIFO locks, exit cleanup), `capture_trace`, and `agent-activity.json` pass deterministic `FakeRunner` tests.
- `make check` exits 0 with 0 `blood lint` findings and 0 `make hygiene` findings.
- Atomic conventional commits landed on local `main`.

## Phase 2 — `cradle-gui` Craft, Agent Presence & Device Settings Panel

Status: implemented (verified with headless `FakeShell` tests and `--headless-check`; visual screenshot review pending).

### Scope
- Crisp `.Pause`, `.Play`, and `.Sliders` vector glyphs (`cmd/cradle-gui/icons.blood`).
- Inspector & search craft overhaul: compact 32 pt horizontal header (removing the 176 pt empty phone outline hero), single-route subtitle folding without duplicate `"Android"` / `"USB"`, flat multi-route switcher (no outer box-in-box), `"Mux warm"` plumbing removed from inspector, and muted `"Find a device"` search placeholder (`cmd/cradle-gui/app.blood`, `cmd/cradle-gui/agent_presence.blood`).
- Take over / Hand back polish: `.Pause` / `.Play` glyphs, hidden on stopped emulators, contextual elevation under `Mirror ↵` when held or agent-active, control status block above primary CTA (never overwritten by transient `action_note`), minute-accurate countdown refresh, and auto-renewal of detached holds (`pid: 0`, 30-min TTL) while actively mirroring (`cmd/cradle-gui/takeover.blood`, `cmd/cradle-gui/agent_presence.blood`, `cmd/cradle-gui/main.blood`).
- Live standalone agent presence fed from `agent-activity.json` and best-effort warm-mux virtual display summaries, with strict single right-aligned row state priority (`NeedsYou` > `You have control` > `<ClientName> acting` > `Mirroring` > `Not reachable` > API detail > wire + alt-wires).
- In-place keyboard-navigable `Device settings` (`Ctrl .` / `⌘.`) panel on ready Android devices (`Theme`, `Text size`, `Stay awake`, emulator-only `Network`, `Reset changes`) backed by `cradle_providers.device_control` (`cmd/cradle-gui/settings_panel.blood`).

### Testable outcomes
- `cmd/cradle-gui/ux_polish_tests.blood` covers row priority, single- vs multi-route inspector, stopped-emulator guards, `action_note` independence, 60 s agent presence expiry, minute countdown refresh, live-mirror hold auto-renewal, and `Device settings` keyboard navigation + `FakeRunner` dispatch.
- `make check` exits 0 with 0 `blood lint` findings and 0 `make hygiene` findings.
- `make build-gui-dev` and `./cradle-gui --headless-check` pass.

## What's Next
1. Push Phase 1 and Phase 2 commits on `main` (after review) and check CI.
2. Capture and review live Linux / macOS screenshots (`cradle-gui --screenshot ...`) including idle, held, agent-active, and `Device settings` states.
3. Verify live behaviour against a running Hydraulics v5 mux + device/emulator (`device_control`, virtual display creation/display line, detached holds, and hold auto-renewal).
