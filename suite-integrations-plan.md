# Cradle Optional Suite Integrations Plan

## Standalone-First Invariant

`cradle` must continue to build, test, and run cleanly as a standalone tool with zero compile-time, link-time, or runtime requirement on `somewhere-net` (`sw-netd`) or `somewhere` (`swd`).

- Every suite integration speaks strictly over a versioned local Unix domain socket contract (`sw.net.v1` HTTP/1.1 or `swd` JSON-lines managed session socket).
- When `sw-netd` is absent, unreachable, or disabled (`CRADLE_NO_SW_NET=1` or `--no-sw-net`), every `cradle` CLI command, MCP tool, and GUI view behaves identically to standalone mode with zero extra errors, warnings, or latency spikes.
- When `--sw-session-socket` is omitted, `cradle mcp` never touches `swd`. On the `swd` side, both `hydraulics` and Cradle's `holds.json` remain optional: `swd` still executes standard `adb` sessions if `hydraulics` or `holds.json` is absent.

---

## Phase 1: Optional `somewhere-net` Route Witness & Uplink Binding (`cradle`)

### Scope
1. **Zero-dependency `sw.net.v1` client (`pkg/core/sw_net.blood`, `pkg/providers/sw_net.blood`):**
   - Optional socket discovery: `SW_NET_SOCKET` > `/run/somewhere/netd/control.sock` (Linux) or `/var/run/somewhere/netd/control.sock` (macOS) > `$XDG_STATE_HOME/somewhere-net/control.sock` > `$HOME/.local/state/somewhere-net/control.sock`. Disabled immediately by `CRADLE_NO_SW_NET=1` or `--no-sw-net`.
   - Strict socket and peer-UID verification matching `somewhere-net/crates/somewhere-net/src/unix_client/verify.rs`: reject symlinks, traversal segments, non-sockets, world-writable sockets, and unauthorized peer UIDs; accept both userspace sockets (`0600`, `peer.uid == euid`) and root-mode sockets under `/run/somewhere/netd` or `/var/run/somewhere/netd` (`peer.uid == 0`, socket owned by `euid` `0600` or `root` `0660` with zero world bits).
   - Bounded HTTP/1.1 over Unix domain socket (`Connection: close`, `Content-Length` + chunked transfer decoding, 512 KiB cap, 300 ms passive probe timeout, 1500 ms explicit call timeout) through a mockable `Runner` method so unit tests never touch the live host daemon.
   - Endpoints: `GET /v1/status`, `POST /v1/uplinks`, `DELETE /v1/uplinks/{id}`, `POST /v1/dns/resolve`.
2. **Route & wrong-backend witness (`device_info`, `describe`, `bundle_failure`):**
   - `device_info` (MCP) and `cradle describe` (CLI): when `sw-netd` is reachable and reports active profiles, uplinks, or a Cradle-managed device binding, attach a compact `network` object (`daemon_instance_id`, `policy_rev`, `connected_profiles`, `uplinks`, `gateway`, and any target `binding`). Omit completely when `sw-netd` is absent or disabled.
   - `bundle_failure`: passively probe `sw-netd` (non-fatal if absent) and write private `0600` `network_witness.json` containing the `sw-netd` snapshot, active Android `adb reverse` routes, any local Cradle uplink binding, and optional DNS verification when `witness.backend_ref` contains a hostname/URL or `witness.expected_host` is supplied. Record explicit collector status (`ok` / `skipped` / `unavailable`) in `manifest.json` so missing evidence is never confused with a verified route. Auto-populate `witness.route_ref` only when empty and a device binding exists.
3. **Optional per-device uplink binding (`cradle net` CLI + private `net-bindings.json`):**
   - `cradle net status [--json]`: inspect `sw-netd` profiles, uplinks, gateway, and Cradle device bindings (clean message when `sw-netd` is absent).
   - `cradle net verify <host> [--profile ID] [--json]`: run `POST /v1/dns/resolve` and report resolved profile, IPs, synthetic IP, and whether it matched `--profile`.
   - `cradle net attach <target> --profile ID (--allow-host HOST | --allow-cidr CIDR) ... [--port N] [--ttl-sec N] [--no-proxy] [--force] [--dry-run] [--json]`: create a scoped `sw-netd` uplink (`POST /v1/uplinks`), bind `adb reverse tcp:<port> localfilesystem:<uplink.sock>`, optionally set Android `global http_proxy` while recording the previous value in private `0600` `net-bindings.json` (under `flock`), and enforce Cradle human holds + local-only guard (rejecting remote SSH peers cleanly). Compensate on partial failure (remove reverse + revoke uplink).
   - `cradle net detach <target> [--force] [--dry-run] [--json]`: remove the `adb reverse` binding, restore `http_proxy` only if it still matches Cradle's bound endpoint, revoke the `sw-netd` uplink (`DELETE /v1/uplinks/{id}`), and remove the binding record.
4. **Quiet `cradle-gui` route line:**
   - Async background probe (never blocking the GUI thread) for active `somewhere-net` profiles / target uplink binding. When active, render one quiet muted line in the inspector meta block (e.g. `Uplink · vsware-qa (2 hosts)` or `VPN · vsware-qa`). Render nothing when `sw-netd` is absent or idle.

### Testable Outcomes (Phase 1)
- Standalone `cradle` with `CRADLE_NO_SW_NET=1` or missing socket passes all existing tests with zero `network` noise and zero errors.
- Unit tests with fake `sw.net.v1` HTTP/1.1 responses (both `Content-Length` and `Transfer-Encoding: chunked`) verify status parsing, DNS verification, uplink create/delete, socket trust checks, `device_info` enrichment, `bundle_failure` `network_witness.json` (present vs skipped vs mismatch), and `cradle net attach`/`detach` compensation & hold enforcement.
- Live read-only smoke test against `/run/somewhere/netd/control.sock` succeeds cleanly on this machine.

---

## Phase 2: Optional `swd` Managed Custody + Hydraulics v5 Parity & Unified Holds (`somewhere` + `cradle`)

### Scope
1. **Unified human hold / control fence (`somewhere/daemon/swd/src/mobile_session/` + `cradle`):**
   - Add `ToolBackendError::HumanHoldActive(String)` mapped to `error_kind: "HumanHoldActive"`, `dispatched: false`.
   - In `GuestMobileBackend` (`backend_plan.rs`): map `controller == "human"` from `control-fence.json` to `ToolBackendError::HumanHoldActive` instead of generic `PolicyBlocked`/`SessionRevoked`.
   - In `LocalAdbBackend`: add optional, zero-dependency reader for Cradle's `holds.json` (`CRADLE_HOLDS_PATH` > `$XDG_RUNTIME_DIR/cradle/holds.json` > `$HOME/.cache/cradle/holds.json`). If the file is absent, succeed with zero overhead. If present and an active non-expired hold (checking PID liveness when `pid > 0`) matches `grant.device_id` (`local:<serial>`) or `grant.serial`, refuse mutations with `ToolBackendError::HumanHoldActive`. If the file exists but is corrupt/unreadable, fail closed on mutations.
   - Re-check holds right before every mutation dispatch (including multi-step mutations).
2. **Optional Hydraulics v5 bridge in `swd` (`daemon/swd/src/mobile_session/hydraulics_bridge.rs`):**
   - Add a mockable `HydraulicsRunner` / `ProcessHydraulicsRunner` invoking `hydraulics` with explicit `--serial <grant.serial>`, bounded timeouts, `kill_on_drop(true)`, and zero shell interpolation.
   - Authorise and dispatch managed Hydraulics v5 tools in `policy.rs` and `LocalAdbBackend` (when `hydraulics` is available, returning honest `ToolUnsupported` if absent):
     - `observe`: `ui_tree` (`compact`, `previous_tag`), `screenshot` (bounded base64/path-confined), `wait_for`, `wait_idle`, `wait_change`, `device_control` (`action == "list"`), `virtual_display` (`action == "list"`).
     - `control`: `act` (semantic selector, `@eN`, `snapshot_id`, `if_tag`, `observe`, `expect`, `timeout_ms`), `act_and_observe`, `device_control` (mutating actions, plus `dry_run`), `virtual_display` (`create`/`destroy`, automatically stamped with session owner `swd:<session_id>` and **cleaned up in `on_revoke`**), `run_batch` (preserving `if_tag` and step policy allowlists).
   - Extend `session_info_reply` with backward-compatible optional fields: `controller` (when known) and `v5_tools` (list of v5 tools supported by this backend).
3. **`cradle` managed-mode v5 & hold parity (`pkg/core/mcp.blood`, `pkg/providers/guard_server.blood`, `pkg/providers/mcp_server.blood`):**
   - Parse optional `controller` and `v5_tools` in `ManagedSessionInfo` (older `swd` without these fields continues to work identically).
   - Forward full v5 arguments (`previous_tag`, `if_tag`, `observe`, `expect`, `timeout_ms`, `device_control`, `virtual_display`, `act_and_observe`) when the managed session advertises support and capabilities permit them; otherwise return clear `Unsupported`/`PolicyBlocked`.
   - Filter managed-mode `tools/list` to reflect the session's capabilities and advertised `v5_tools` (never advertising `fleet_run`).
   - Preserve structured recovery hints (`HumanHoldActive`, `SnapshotChanged`, `dispatched`, `retry`, `next`) on managed tool errors.

### Testable Outcomes (Phase 2)
- `somewhere`: `heavy cargo test -p swd --lib mobile_session` and `heavy cargo clippy -p swd --lib --tests -- -D warnings` pass, covering unified `holds.json` fencing (active hold, expired hold, dead PID, corrupt fail-closed, absent file no-op), `GuestMobileBackend` `HumanHoldActive`, Hydraulics v5 dispatch (`ui_tree`, guarded `act`, `device_control`, `virtual_display` + revoke cleanup, `run_batch`), and fallback when `hydraulics` is absent.
- `cradle`: `make pre-push` passes with full unit/integration tests covering backward-compatible `session_info`, managed v5 tool forwarding, `tools/list` filtering, `HumanHoldActive` recovery hints, and standalone zero-dependency operation.

---

## What's Next
- Execute Phase 1 in `cradle`, review with Astra, fix accepted findings, and commit/verify.
- Execute Phase 2 across `somewhere` (`swd`) and `cradle`, review with Astra, fix accepted findings, and commit/verify.
- Install updated `cradle` and `cradle-gui`, push green `cradle` commits to `main`, verify GitHub CI, and report `somewhere` status cleanly.
