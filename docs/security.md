# Security model

Skeleton Engine controls input and can execute user-approved automation, so its local configuration has the same trust level as the logged-in user.

## Boundaries

- API binds to loopback and rejects public bind addresses.
- Sensitive endpoints require a random local token stored with mode `0600`.
- The dashboard sends action IDs, not arbitrary executable payloads.
- Shell and AppleScript definitions are persisted before execution and logged.
- Dangerous shell creation requires the literal confirmation `APPROVE DANGEROUS ACTION`.
- Macros and configuration imports containing shell or AppleScript require the same explicit confirmation.
- Shell execution uses an argument vector (`/bin/zsh -lc`), never Python `shell=True`, and has a process-group timeout.
- HTTP actions are loopback-only unless explicitly enabled.
- Action workers, queues, macros, camera buffers, histories, logs, WebSocket queues, and preview buffers are bounded.
- SQLite uses restrictive permissions, transactions, WAL, schema versioning, and corruption recovery to a timestamped file.

The dangerous-command validator is a guard rail, not a shell sandbox. A user-approved command can still modify all data accessible to that account. Prefer built-in actions, Shortcuts, or a dedicated executable with narrow behavior.

## Kill switches

1. Reserved two-fist STOP held for one second.
2. Global `Cmd+Shift+G` hotkey.
3. Menu bar **Pause**.
4. Authenticated `POST /api/engine/pause`.
5. `gesture-command stop` for the daemon.

Pause cancels admission of new work and releases held input. Shutdown also releases all input. The reserved STOP definition cannot be deleted or remapped through the API.

## Threat assumptions

The design protects against accidental remote exposure, direct HTTP command injection, obvious dangerous command creation, runaway work, and accidental gesture firing. It does not protect against another process already running as the same macOS user that can read the database/token, replace the checkout interpreter, inject code, or use Accessibility independently.

## Reporting and review

Do not include API tokens, database contents, custom scripts, or user paths in bug reports. Run `make security`, review dependencies and GitHub Actions results, and inspect the exported configuration before sharing it.
