# Development

## Repository layout

- `src/gesture_command/camera`: device discovery and reconnecting capture.
- `src/gesture_command/tracking`: model management and MediaPipe adapter.
- `src/gesture_command/gestures`: static, dynamic, composite, continuous, state, recording.
- `src/gesture_command/actions`: typed specifications, security, bounded executor/macros.
- `src/gesture_command/macos`: Quartz/AppKit/pynput adapter, display topology, service, menu bar.
- `src/gesture_command/engine_runtime.py`: orchestration and hot reload.
- `src/gesture_command/api`: local FastAPI boundary.
- `src/gesture_command/daemon`: foreground/detached lifecycle.
- `frontend`: dashboard source and dependency-free Node build/tests.
- `tests`: synthetic unit and integration suite.

The domain layer does not import MediaPipe, OpenCV, Quartz, or FastAPI. Hardware adapters are lazy so tests and CLI catalog commands work without camera or Accessibility permission.

## Environment and commands

```bash
uv sync --locked --extra dev --python 3.12
make test
make security
make build
make dev
```

`make test` runs formatting checks, Ruff, strict mypy, Node tests/build, then pytest. Add a focused test first during iteration; run the full gate before committing.

## Adding a gesture

1. Add a side-effect-free detector or recognizer in the appropriate gesture module.
2. Seed its declarative database row with conservative policy defaults.
3. Add synthetic positive, ambiguous, jitter, and negative cases.
4. Ensure state-machine dwell/cooldown behavior is covered.
5. Add its user-facing documentation.

## Adding an action

1. Extend the discriminated `ActionSpec` model.
2. Add the executor branch and platform adapter method.
3. Decide whether it is safe, dangerous, or external-network capable.
4. Add timeout/cancellation, test-mode, and failure tests.
5. Update the dashboard builder and `docs/actions.md`.

Never accept a raw executable action on a test/run endpoint. API requests may create a validated stored record; execution always resolves that record by ID.

## Database changes

Add an idempotent schema migration and bump the schema version. Keep writes transactional and configuration revision updates atomic. Export/import remains the stable user migration format; internal table layout is not a public API.

## Performance work

Measure capture FPS, inference FPS, gesture/action latency, CPU, and RSS before optimizing. Default capture is 640×480 with a latest-frame buffer; do not introduce unbounded per-frame queues. Long work belongs in bounded action workers. Preview encoding must remain opt-in.

## macOS validation matrix

CI runs on Apple-hosted macOS for Python 3.11 and 3.12 but has no interactive camera or Accessibility grant. Before a release, run the physical checklist in `docs/installation.md` on at least one Apple Silicon Mac, with internal/USB cameras and a two-display Retina arrangement when available. Record unavailable hardware honestly.
