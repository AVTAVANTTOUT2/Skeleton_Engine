# Implementation status and release plan

The original proof-of-concept plan has been superseded by the modular 1.0 architecture. Completed work includes camera recovery, MediaPipe task tracking, gesture families and state safety, multi-display mouse control, typed actions/macros, SQLite profiles, headless daemon, authenticated API/WebSocket, dashboard, LaunchAgent, menu bar, diagnostics, tests, and documentation.

## Release gate

- Python formatting, lint, strict typing, unit/integration tests.
- Frontend tests and reproducible bundled build.
- Security scan and wheel/sdist build.
- CLI doctor on the release Mac.
- Physical camera and Accessibility checklist, with device names recorded.
- Cursor, all click variants, drag, both scroll axes, media, window/system actions, Shortcuts, AppleScript, shell, and macro smoke tests in Test Mode first.
- LaunchAgent logout/login validation.
- Ten-minute and eight-hour soak runs with FPS, CPU, RSS, and latency samples.

## Post-1.0 candidates

These are enhancements, not architectural blockers:

- Signed/notarized universal application bundle and guided permission onboarding.
- A larger opt-in recorded-gesture classifier after collecting representative local datasets.
- Native Swift menu-bar client and richer camera device metadata.
- Per-monitor camera zones and user-selectable cursor/display routing strategies.
- Exported observability snapshots and long-duration benchmark automation.

Every future change must preserve loopback defaults, stored-action execution, bounded queues/workers, the reserved STOP gesture, test mode, and headless operation.
