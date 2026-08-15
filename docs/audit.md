# Production-readiness audit

Audit date: 2026-08-15  
Baseline: `a6870f3` (`main`)  
Target host used for the audit: macOS 26.5.1, Apple M4, arm64, 32 GiB RAM

## Executive summary

The baseline repository is a compact proof of concept, not a safe daily-control product. It contains a useful MediaPipe Hand Landmarker wrapper, eight static detectors, five continuous channels, dwell/cooldown filtering, a threaded OpenCV capture loop, simple pynput/Quartz actions, a debug window, and JSON hot reload. It has no automated tests, local API, dashboard, database, daemon controller, LaunchAgent, application profiles, dynamic/two-hand gestures, secure action boundary, robust mouse state machine, packaging assets, CI, or recovery supervision.

The production design keeps the useful landmark and detector concepts, but moves all hardware and side effects behind adapters. Recognition, state, routing, persistence, action execution, API, and UI must remain independently testable.

## Baseline architecture

| Module | Current role | Main concern |
|---|---|---|
| `capture.py` | Background OpenCV frame capture | No reconnection, freshness signal, failure backoff, or AVFoundation selection |
| `tracker.py` | MediaPipe video-mode landmarker and model download | Synthetic timestamps and unverified non-atomic download |
| `recognizer.py` | Eight hard-coded static heuristics | Orientation/scale fragility and no gesture definitions |
| `filters.py` | One state machine per handedness label | Cooldown blocks all gestures on that hand; overrides are incomplete |
| `continuous.py` | Five normalized continuous channels | State is not isolated per hand and is not rebuilt on reload |
| `actions.py` | Keyboard, mouse, shell, and macro side effects | Arbitrary `shell=True`, no validation, result, timeout, cancellation, or bounded executor |
| `continuous_actions.py` | Volume, brightness, scroll, zoom, AppleScript | Subprocess/event flooding and legacy media-key assumptions |
| `mouse_mode.py` | Cursor, tap clicks, vertical scroll | Hard-coded 1920×1080 and incomplete unsafe click heuristics |
| `mapper.py` | JSON loading and accessors | Weak validation and only partial hot reload |
| `engine.py` | Capture-to-action monolithic loop | UI coupling, busy loops, unbounded action threads, no service/API boundary |
| `debug.py` | OpenCV-only visualization | Not usable for a permanent headless service |
| `cli.py` | Four proof-of-concept commands | No daemon, database, service, doctor, export/import, profiles, or macros |

There are no test modules and no frontend source in the baseline.

## Correctness defects

- `MouseMode` defaults to 1920×1080 and maps only a fixed central 60% camera rectangle. It ignores display origins, negative coordinates, Retina logical points, rotations, arrangements, and active display selection.
- Mouse click detection is a single-frame fingertip-Y delta. Normal hand motion or tracker jitter can click; it cannot reliably distinguish tap, pinch, drag, hold, double/triple click, or scroll.
- Losing a hand resets tracking variables but has no universal release path for a pressed mouse button or key.
- `Camera._capture_loop` spins continuously on read failure, has no reconnect/backoff, no stop-aware blocking strategy, no frame sequence/timestamp, and can leave its daemon thread touching a capture object after the two-second join timeout.
- The engine repeatedly processes the same frame as fast as the CPU permits because `Camera.read()` has no freshness contract. When no frame exists, the headless loop also busy-spins.
- `HandTracker` increments its MediaPipe video timestamp by a fixed 33 ms, regardless of actual capture time, skipped frames, stalls, or reconnection.
- The model downloader has no timeout, checksum, atomic temporary file, content validation, or cleanup. A partial file is accepted forever merely because the path exists.
- `FilterPipeline` has one filter per `Left`/`Right` string, so the cooldown of one gesture suppresses every other gesture for that hand. It applies only dwell/cooldown overrides, not per-gesture confidence or debounce. The declared `FIRED` state is unreachable.
- Hand identity is only the handedness label. Classification swaps or two detections with the same label corrupt state continuity.
- Gesture detectors rely mostly on image-space Y ordering and fixed absolute normalized distances. Wrist rotation, perspective, hand scale, handedness, partial occlusion, and foreshortening produce false positives and false negatives.
- `pinch` competes with every other static detector in a best-score loop and can dominate unrelated postures. There is no ambiguity margin.
- Continuous recognizer/channel state is shared by name, so two hands can overwrite each other. Missing hands do not consistently deactivate every channel.
- Hot reload calls `Config.check_reload()` but never rebuilds filter defaults/overrides, continuous channels/actions, camera selection, hotkey, debug mode, active gestures, or mouse parameters. The README therefore overstates hot reload.
- Invalid JSON is logged and swallowed. There is no transactional validation before replacing live state and no observable health failure.
- The bundled default config is outside package data; an installed wheel can silently fall back to a smaller inline default.
- `detect_every` is not validated; zero crashes modulo operations.
- Action exceptions happen on detached threads and are neither captured nor exposed. Each fired action creates a new thread, without a queue bound or shutdown join.
- The `timeout` argument to `execute_shell` is ignored. Macros block their detached worker with `sleep`, have no overall deadline, nesting bound, cancellation, structured error, or cleanup.
- Shutdown assumes the global hotkey listener exists and does not centrally release held inputs or terminate child processes.

## Security findings

- Critical: custom configuration executes arbitrary strings with `subprocess.Popen(..., shell=True)`. Any future HTTP config endpoint built on this would become unauthenticated remote code execution if exposed.
- Critical: action dictionaries have no schema, trust level, immutable identifier, approval record, origin, or audit trail.
- High: AppleScript and shell actions are not separated from built-ins and cannot be disabled independently.
- High: model download is a supply-chain boundary without integrity verification or atomic installation.
- High: no API authentication, origin checks, host restriction, CSRF protection, or safe default exists because no API exists yet.
- Medium: subprocess stdout/stderr are discarded, exit status is lost, and processes are not tracked or killed on timeout/shutdown.
- Medium: notification AppleScript and global hotkey setup swallow every exception, hiding permission and integrity failures.
- Medium: configuration files are created without explicitly restrictive permissions.
- Medium: there is no redaction policy for logs that will eventually contain commands, scripts, URLs, and errors.

Required remediation: bind to `127.0.0.1` by default; token-protect mutations; validate typed action schemas; execute stored/approved action IDs only; use argument-vector execution when possible; make custom shell/AppleScript an explicit dangerous capability; bound queues, time, output, and recursion; audit every attempt and result.

## Performance and long-running stability

- The uncapped main loop can re-run inference on duplicate frames and consume a core even when the camera is unavailable.
- The capture thread has no backoff on failure and no automatic recovery.
- Every action can allocate a new thread; continuous volume creates repeated `osascript` processes.
- Full-resolution frames can flow through capture, flip, conversion, inference, and overlay without separate inference/preview sizing.
- There is no bounded event bus, backpressure policy, queue-depth metric, or slow-client handling.
- There are no CPU, RSS, capture FPS, tracking FPS, gesture latency, or action latency metrics.
- Live objects are generally closed on the normal engine path, but abnormal constructor failures can leave earlier resources alive. There is no soak test.

The replacement uses latest-frame capture, bounded queues, explicit ownership/close order, monotonic timestamps, inference resolution defaults of 640×480, configurable preview cadence, worker limits, subprocess deadlines, and observable metrics.

## macOS and Apple Silicon findings

- The audit host exposes only `OBS Virtual Camera`; no physical camera can be claimed as tested.
- The audit host has one 1920×1080 main display. Multi-display and Retina behavior cannot be hardware-validated here, so it must be covered through Quartz topology adapters and tests with artificial positive/negative display origins and scale factors.
- OpenCV should request `CAP_AVFOUNDATION` on macOS. Integer indices remain backend-specific; AVFoundation discovery is needed to show stable names/unique IDs and to map them to indices when possible.
- Camera use requires Privacy & Security → Camera authorization for the executable or its signed app wrapper.
- Input synthesis and global keyboard monitoring require Privacy & Security → Accessibility; some launch modes may also require Input Monitoring. The process should detect trust with `AXIsProcessTrustedWithOptions` and explain the exact pane.
- Quartz operates in global display coordinates measured in logical points; pixel resolution and Retina backing scale must not be substituted for cursor coordinates. Display origins may be negative.
- `pynput` can synthesize clicks and double clicks, but relying on it alone hides CoreGraphics event details needed for drag, horizontal/continuous scroll, event flags, and robust cleanup.
- `NSWorkspace.sharedWorkspace().frontmostApplication()` is the appropriate local app-profile source; it must be optional in non-macOS/unit-test contexts.
- Mission Control, spaces, app switching, desktop, media, and window actions vary by user shortcuts and macOS release. Prefer documented key equivalents and System Events/Shortcuts adapters with actionable permission failures.
- Brightness media-key injection does not reliably control third-party displays. It is supported as best effort, not a universal guarantee.
- The audit host is arm64/M4. M1, M2, M3, and M5 cannot be truthfully hardware-tested here; compatibility is enforced with universal/arm64 wheels and CI, while the report must retain that limitation.
- Current PyPI inspection found native macOS arm64 wheels for MediaPipe 1.0.1 (classifiers through Python 3.12) and OpenCV 5.0.0.93 (abi3 arm64). The product targets Python 3.11–3.12 rather than the host's Python 3.14 because MediaPipe does not advertise 3.13/3.14 support.

## False-positive analysis

The baseline has dwell, cooldown, a minimum confidence, two-frame debounce, continuous smoothing, a dead zone, and an activation delay. These are good primitives but insufficient as wired:

- no disarmed-by-default daily safety mode;
- no explicit arming gesture/zone;
- no global STOP gesture;
- no hysteresis between enter and exit confidence;
- no minimum landmark stability;
- no velocity/trajectory normalization;
- no ambiguity rejection between competing gestures;
- no per-gesture handedness/zone/profile constraints;
- no loss-of-hand timeout that releases side effects;
- no temporal dynamic recognizer;
- no two-hand synchronization window;
- no dry-run/test mode at the action boundary.

## Missing product capabilities

All of the following are absent in the baseline: full mouse state machine, display topology, calibration, dynamic gestures, two-hand combinations, recording/samples, profile/rule routing, typed action registry, safe custom actions, bounded asynchronous macros, SQLite, event log, import/export/backup/reset, local API, WebSocket events, dashboard, live stream controls, daemon process control, LaunchAgent, menu bar, doctor command, service CLI, frontend/build/tests, automated Python tests, CI, security checks, installer, app bundle, and operational documentation.

## Acceptance strategy

1. Preserve static gesture names and improve their detector contracts.
2. Build pure, synthetic-data-testable gesture and state layers first.
3. Put all side effects behind a macOS controller and typed action executor.
4. Persist configuration and mappings transactionally in SQLite.
5. Run recognition independently; attach API/dashboard as optional clients.
6. Add daemon/service/menu adapters only after safe shutdown and kill switches exist.
7. Validate with unit/integration/CLI/API/frontend/build checks, then run only the macOS hardware actions for which this host has explicit permission and suitable hardware.

