# Macros

Macros are ordered, non-blocking action sequences. Steps use the same typed action schema as regular actions and may include delays or another stored macro.

```json
{
  "name": "Open Safari",
  "timeout_s": 8,
  "steps": [
    {"type": "keypress", "keys": "cmd+space"},
    {"type": "delay", "ms": 300},
    {"type": "text", "value": "Safari"},
    {"type": "keypress", "keys": "enter"}
  ]
}
```

The dashboard macro builder adds, removes, and reorders typed steps without editing JSON. Macros are persisted transactionally in `macros` and `macro_steps`.

## Runtime rules

- Every macro has an overall deadline in addition to per-step timeouts.
- Execution occurs in the bounded action pool, never the camera/inference thread.
- A failed step aborts the remaining sequence and records the error.
- Stop, pause, or shutdown signals cooperative cancellation.
- Nested macros are allowed with a fixed recursion-depth limit; recursive cycles fail safely.
- Held mouse buttons and keyboard modifiers are released after errors or engine shutdown.
- Test Mode walks and reports the sequence without producing external effects.

Use short, deterministic steps. Prefer the native `shortcut` or `open_app` type over shell commands. Give UI transitions a deliberate delay and keep the macro timeout slightly above the expected total duration.
