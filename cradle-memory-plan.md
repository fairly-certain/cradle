# Cradle Memory Optimisation Plan

Empirical memory hill-climb for `cradle` and `cradle-gui` on **macOS (Apple Silicon)** and **Linux (x86-64 Wayland)** on Blood `v0.0.25`.

## 1. Measured Baselines (HEAD `fd3b69e`, installed `cradle-gui` `--opt 3 --lto thin`)

| Platform & Process | Metric | Baseline | Root Cause Proven by Profiling |
|---|---|---:|---|
| **macOS Apple Silicon** `cradle-gui` (steady idle `t=6-22s`) | Physical Footprint | **`65 MB`** (`43 MB` rare 1-drawable run; `256-274 MB` peak) | `29 MB` dirty `IOSurface` (`3 x 9.5 MiB` Retina drawables from rapid startup batches/springs) + `16-18 MB` dirty `Malloc Small` (`10.65 MB` = 10 permanent `PoolTasks` threads x `1.016 MiB` `std.rt.arena_block_new` via `_posix_memalign` + `slab_chunk_new`) + `8.3 MB` Metal textures |
| **macOS Apple Silicon** `cradle-gui` | RSS / Threads | **`84-92 MB` RSS**, **`23` threads** (`11` Blood) | 10 `PoolTasks` workers permanently parked after startup burst (`with_timeout` forks in `runner.blood` + `fwd` fork in `main.blood` + 6-10 discovery forks in `providers.blood`) |
| **Linux x86-64 Wayland** `cradle-gui` (steady idle `t=1-20s`) | `VmRSS` / `RssAnon` / `Threads` | **`108.5 MiB` RSS**, **`23.2 MiB` `RssAnon`** (private dirty), **`20` threads**, **`1,819 MiB` `VmPeak`** | (1) `~10-11 MiB` `RssAnon` + 10 threads from the same 10 permanent `PoolTasks` workers; (2) **`17.6 MiB` RSS / `5.2 MiB` `RssAnon` / 7 threads** from `wgpu-native` probing EGL (`libEGL_mesa` + `libgallium`) and 8 unused Vulkan ICDs (`lvp`, `nouveau`, ...); (3) `4.1 MiB` `pkg/ui` CPU glyph atlas; (4) `2.7 MiB` `ui.Scene` peak heap |
| **Linux x86-64** `cradle mcp` after `list_devices` | `VmRSS` / `RssAnon` / `Threads` | **`6.2 MiB` RSS**, `864 KiB` Anon, **`10` threads** | 6-7 permanent `PoolTasks` threads spawned by parallel discovery and `with_timeout` |
| **Workspace** `blood lint` | Findings | `3` advice (`banned_knob_name`) | Public params named `cfg` instead of `config` in `cmd/cradle-gui/main.blood` |

## 2. Phases & Testable Outcomes

### Phase 1 (Wave 1): Collapse `PoolTasks` Worker Explosion & Linux GPU Loader Hygiene
- **Eliminate redundant `with_timeout` `PoolTasks` forks in `pkg/providers/runner.blood`:**
  - `sys_unix_roundtrip_bounded`, `sys_unix_roundtrip_private_until`, `sys_unix_roundtrip`, and `sys_adb_tcp_query_cancel` already enforce `deadline_ns` on every `connect`/`Poll.wait`/`send`/`recv` with non-blocking sockets. Removing redundant `with_timeout` wrappers eliminates 4 nested `PoolTasks` worker threads with identical timeout/cancel behaviour.
  - Right-size upfront scratch buffers in `runner.blood`: `sys_run_cmd_cancel` chunks `65_536/16_384 -> 4_096/1_024`, Unix/ADB reply buffers `4_096 -> 1_024` (still growing automatically up to `max_bytes`).
- **Single-thread multiplexed subprocess discovery (`pkg/providers/parallel_io.blood` + `providers.blood`):**
  - Implement single-threaded concurrent `std.sys.spawn_io` subprocess multiplexing (`run_cmds_multiplexed_staged_cancel`) with per-command deadlines, `stop` cancellation, bounded tail rings, and immediate fast-phase completion signalling while slow iOS commands keep streaming in the same loop.
  - Wire into `Runner.Live`, `Runner.Worker`, and `SharedRunner.Worker` so `discover_all_parallel_progressive_with_shared_runner_cancel` runs local AVDs/ADB inline and runs all external subprocesses concurrently on **0 extra `PoolTasks` threads** (retaining the mock-compatible fallback when a test `SharedRunner` does not implement batched spawn).
  - Remove the redundant `fwd = fork` forwarding thread in `cmd/cradle-gui/main.blood`.
- **Safe Linux EGL loader hygiene (`pkg/providers/linux_gpu_env.blood` + `cmd/cradle-gui/main.blood`):**
  - Strictly single-threaded BEFORE `ui.Window.open(...)` on Linux (never calling `unsetenv` once GPU/runtime threads exist, and never filtering `VK_LOADER_DRIVERS_DISABLE` so containers/Lavapipe/hybrid GPUs stay 100% intact):
    - Snapshot `std.sys.Env.vars_bytes()` into a clean `WorkerEnv.child_env` (stripping `__EGL_VENDOR_LIBRARY_FILENAMES`, skipping the guard if any env entry is non-UTF-8 or contains NUL).
    - Set `__EGL_VENDOR_LIBRARY_FILENAMES=/dev/null` only if unset AND at least one Vulkan ICD `.json` manifest exists in `/usr/share/vulkan/icd.d` or `/etc/vulkan/icd.d` (eliminates unused `libEGL_mesa` + `libgallium` + 7 Mesa threads).
    - Pass `child_env` via `std.sys.Command.env` when spawning child processes (`hydraulics`, `emulator`, `sw`, `adb`, `ssh`) so no child ever inherits `__EGL_VENDOR_LIBRARY_FILENAMES=/dev/null`.
- **Testable outcomes (Wave 1 Linux measured):**
  - `cradle-gui` dropped from `20` threads (`11` Blood + `9` Mesa) to **`6` threads** (`3` Blood + `2` RADV disk-cache + `1` main), **`108.5 MiB -> 94.0 MiB` `VmRSS`** (`-14.5 MiB`), **`23.2 MiB -> 18.4 MiB` `RssAnon`** (`-4.8 MiB`), `0` bytes growth from `t=3s` to `t=8s`.
  - `cradle mcp` after `list_devices` dropped from `10` threads / `864 KiB` `RssAnon` to **`4` threads / `488 KiB` `RssAnon`**.
  - `cradle list --json` runs on 1 thread in **`0.07-0.10 s`** (`17` devices, `18` targets, `0` warnings).
  - `cradle-gui --screenshot` renders valid `1920x1280` PNGs on both hardware RADV and Lavapipe software Vulkan.
  - `make hygiene`, `blood check`, `make test-release`, and `pkg/providers/memory_opt_tests.blood` pass (respecting the 750-line file-size ratchet).

### Phase 2 (Wave 2): macOS `IOSurface` Coalescing, Steady-State Zero-Alloc GUI & Lint Zero
- **Eliminate startup `IOSurface` drawable burst on macOS (`cmd/cradle-gui/main.blood` & `app.blood`):**
  - Pre-read zero-spawn local AVD `.ini` files (`< 0.2 ms`) before opening the window so Frame 0 already renders local devices without an immediate `loading -> AVD` double-present, passing the prefetch to `disc_job` to avoid re-reading.
  - Coalesce non-interactive background redraws (`drain_background_channels` when `!wants_now`) with a short frame-pacing window (`>= 33 ms`) so CoreAnimation reuses Drawable #1 instead of allocating 3 concurrent `9.5 MiB` Retina IOSurfaces (`29 MB -> 9.7-19 MB` target).
  - Suppress startup selection/portrait spring animations during initial `gen == 0` hydration while preserving smooth springs on every user click and keyboard navigation.
- **Heap retention, `ui.Scene` sizing & steady-state zero-alloc hygiene (`cmd/cradle-gui/app.blood`, `main.blood`, `memory_opt_tests.blood`):**
  - Clear `logs_text`, `logs_device`, `view_cache.log_lines`, and `view_cache.logs_header` whenever the logs drawer closes.
  - Tune `initial_scene_capacity(device_count)` to avoid doubling `Shown`/`Decl`/`Bindings`/`Authority` slabs on the first real device list.
  - Fix `drain_sub_conn` to reuse `sub.rx.clear()` when `start == raw.len()` instead of allocating a fresh `Bytes.with_capacity(512)` on every live stats line; lock with `@budget(max_heap_allocs: 0)` test.
  - Rename the 3 `cfg` public worker params in `cmd/cradle-gui/main.blood` to `config` for 0 `blood lint` findings.
- **Testable outcomes:**
  - Mac `cradle-gui` Physical Footprint drops from `65 MB` to `< 40 MB` (target `~28-36 MB`), with `Malloc Small` down from `16-18 MB` to `< 8 MB` and `IOSurface` down from `29 MB` to `9.7-19 MB`.
  - `blood lint` reports `0 lint findings`, `make pre-push` passes, and new `cmd/cradle-gui/memory_opt_tests.blood` passes (all new files `<= 750` lines).

### Phase 3 (Wave 3): Live Linux & Mac Re-Measurement, Reinstall & Push `main`
- Run Astra `high` review on Wave 1 and Wave 2 (critically filtering real bugs vs pure nitpicks).
- Rebuild and reinstall (`make install`) on Linux and Apple Silicon Mac, record before/after measurements on both hosts (including 20s idle stability and `cradle list --json` speed), push to `main`, and verify GitHub CI green.

## What's Next
- Execute Phase 1 (Wave 1) in Cradle using Helium subagents, verify locally (and/or Boat for full release suite), then run Astra `high` review.
