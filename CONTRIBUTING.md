# Contributing to Cradle

Contributions are welcome. Keep pull requests focused and tested.

## Development workflow

1. Install [Blood](https://github.com/anomalyco/blood) `0.0.23`.
2. Run the full verification gate before opening a PR:

   ```bash
   make check
   ```

   This runs `blood check --all-errors`, `blood lint`, and `blood test --release`. All three must pass with zero lint findings.

## Architectural guidelines

- **Keep `pkg/core` pure (`needs {}`).** Parsing, hardware deduplication, route selection, QR encoding, and safety guards live in `pkg/core` with deterministic unit tests.
- **Route all I/O through `Runner`.** Subprocess execution, environment variables, and filesystem access belong in `pkg/providers` behind the `Runner` effect so tests run offline with `FakeRunner`.
- **Preserve the Apache-2.0 clean-room boundary.** Never embed, link, or vendor GPL-licensed mobile tools (`pymobiledevice3`, `ios-pilot`, etc.). Invoke them strictly as optional external subprocesses on `PATH` when available.
- **Sanitise test fixtures.** Never commit real hardware serial numbers, UDIDs, private IP addresses, or client names in tests or documentation.
