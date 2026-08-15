# Skeleton Engine
- macOS-only local-first hand-control product; Python package under `src/gesture_command`.
- Core invariant: recognition and action execution must run headless without API/dashboard.
- Core invariant: all action execution crosses a validated action registry; HTTP input never executes arbitrary shell/AppleScript directly.
- Core invariant: fail safe—loss of hand, STOP gesture, global hotkey, API pause, or shutdown releases held buttons/keys and disarms actions.
- Read `mem:tech_stack` for runtime/toolchain pins.
- Read `mem:conventions` for architecture and safety conventions.
- Read `mem:suggested_commands` and `mem:task_completion` for supported workflows.