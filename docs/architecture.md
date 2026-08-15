# Architecture

Skeleton Engine is a local-first event pipeline. The camera/recognition engine owns no web state and the web server owns no hardware. They communicate through typed service interfaces and a bounded event bus when hosted in one daemon process.

```text
CameraSource -> HandTracker -> GestureRegistry
                         |-> TemporalHistory -> DynamicRecognizer
                         |-> CompositeRecognizer
                                      |
                               GestureStateMachine
                                      |
                                Rule/Profile Router
                                      |
                            Bounded Action Executor
                                      |
                              macOS Platform Adapter

SQLite Repository <-> Engine Services <-> Local FastAPI/WebSocket <-> Static Dashboard
```

## Boundaries

- **Camera** owns device discovery, AVFoundation/OpenCV capture, latest-frame synchronization, reconnect/backoff, and capture metrics.
- **Tracking** converts frames into immutable normalized hand observations with real monotonic timestamps and stable short-lived track IDs.
- **Gestures** contains independent definitions. Static, temporal, two-hand, and recorded-sample recognizers share a result contract but not internal state.
- **Safety state** applies confidence hysteresis, stability, dwell, cooldown, arming, STOP, hand loss, active zones, and test mode before routing.
- **Routing** resolves global mappings and active-application overrides. Conditions are deliberately a small typed vocabulary.
- **Actions** validates persisted action definitions, checks dangerous-action approval, and submits work to a bounded executor. Only this layer may invoke platform side effects.
- **Macros** run sequentially inside one worker with cancellation, nesting, step, and total-time limits. They never sleep or block on the recognition thread.
- **Persistence** stores settings, gestures, samples, actions, macros, profiles, mappings, and events in SQLite with foreign keys and schema migrations.
- **API** binds to loopback by default, authenticates mutations, never accepts an unpersisted shell command for execution, and streams state through WebSocket.
- **Dashboard** is a replaceable static client. Stopping or closing it does not stop the engine.
- **Daemon/service** owns process lifecycle, PID/state files, signal handling, and per-user LaunchAgent installation.
- **Platform adapter** encapsulates Quartz, AppKit, AppleScript, Shortcuts, and pynput so non-hardware tests cannot accidentally control the developer's Mac.

## Runtime concurrency

One capture thread keeps only the latest frame. One engine thread performs inference and recognition. A bounded action pool handles independent actions; each macro occupies one worker and has a deadline. FastAPI runs on its own asyncio loop. Event subscribers have bounded drop-oldest queues so a slow dashboard never stalls recognition.

## Fail-safe invariant

Pause, STOP, hand loss during a held interaction, service shutdown, executor failure, and camera loss all converge on `release_all()`. That path releases mouse buttons and keyboard modifiers, clears pending continuous state, disarms routing, and records the reason.

## Configuration flow

The database is canonical. API/CLI mutations validate a complete typed object, commit it transactionally, then publish a configuration revision. Engine components that support live changes apply the revision atomically. Camera or tracker changes perform a supervised component restart; UI labels this explicitly rather than claiming every setting is mutation-free.

