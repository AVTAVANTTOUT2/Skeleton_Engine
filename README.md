# Skeleton Engine

Skeleton Engine is a local-first hand-control layer for macOS. A headless Python service captures a camera, tracks hands with MediaPipe, recognizes static, temporal, two-hand, continuous, and recorded gestures, then routes them to guarded macOS actions. The dashboard is an administration client; it is not required while the engine runs.

## Daily-use capabilities

- Full pointer control across the virtual multi-display desktop: movement, left/right/double/triple click, press/release, drag, two-axis scroll, zoom, back/forward, Mission Control, Spaces, app switching, and Show Desktop.
- Eight built-in static gestures, twelve temporal gestures, two-hand combinations, five continuous channels, and recorded landmark sequences.
- Per-gesture confidence, dwell, cooldown, hysteresis, handedness, stability, activation-zone, armed/disarmed, pause, test mode, and reserved two-fist STOP controls.
- Typed actions for keyboard, text, mouse, shell, AppleScript, Shortcuts, loopback HTTP, applications, media, windows, system controls, delays, and non-blocking macros.
- SQLite configuration, application profiles, conditional mappings, event logs, import/export, backup, reset, and revision-based hot reload.
- Loopback-only FastAPI service, authenticated mutations, WebSocket events, optional MJPEG preview, modern dependency-free dashboard, CLI, LaunchAgent, and light menu-bar wrapper.

## Requirements

- macOS 13 or newer, Apple Silicon preferred.
- Python 3.11 or 3.12. MediaPipe does not currently support Python 3.13+ for this project.
- A camera recognized by AVFoundation/OpenCV.
- Node.js/npm only to rebuild the bundled dashboard.
- Camera, Accessibility, and Input Monitoring permission. Automation permission may also be requested for AppleScript-controlled apps.

## Install

```bash
git clone https://github.com/L-ubu/Skeleton_Engine.git
cd Skeleton_Engine
./install.sh
```

Install and enable login startup in one step:

```bash
./install.sh --service
```

Then grant the permissions shown by the installer and verify the host:

```bash
.venv/bin/gesture-command doctor
.venv/bin/gesture-command start
```

Open `http://127.0.0.1:8766`. The local API token is created with mode `0600`; the dashboard asks for it once for write operations. Show it locally with:

```bash
cat "$HOME/Library/Application Support/SkeletonEngine/api-token"
```

## Safety model

The engine starts disarmed. Hold an open palm to arm it. Hold a fist to disarm it. Two fists held for one second are a reserved STOP gesture and immediately pause all action execution. `Cmd+Shift+G`, the menu bar, and `POST /api/engine/pause` are additional kill switches. Use Test Mode while tuning mappings.

Shell and AppleScript actions can only execute from stored database records. Dangerous shell commands require the exact creation confirmation `APPROVE DANGEROUS ACTION`; arbitrary action specifications sent to the test endpoint are rejected. The API binds only to loopback unless the source code safety policy is deliberately changed.

## Common commands

```bash
gesture-command start                 # detached local daemon
gesture-command daemon                # foreground/headless engine + API
gesture-command stop
gesture-command status
gesture-command calibrate
gesture-command gestures
gesture-command actions
gesture-command profiles
gesture-command macros
gesture-command config export backup.json
gesture-command service-install
gesture-command service-status
gesture-command doctor
```

When running from the checkout, prefix commands with `.venv/bin/`.

## Development

```bash
make test
make build
make dev
make app       # unsigned dist/SkeletonEngine.app menu-bar wrapper
```

The default camera processing size is 640×480. Camera capture, MediaPipe inference, recognition, and bounded action execution are separated so shell/macro work cannot stall the vision loop. Video preview is off by default.

## Documentation

- [Architecture](docs/architecture.md)
- [Installation and permissions](docs/installation.md)
- [Gesture catalog and tuning](docs/gestures.md)
- [Action catalog](docs/actions.md)
- [Macros](docs/macros.md)
- [Application profiles](docs/profiles.md)
- [Local API](docs/api.md)
- [Security](docs/security.md)
- [Troubleshooting](docs/troubleshooting.md)
- [Development](docs/development.md)
- [Baseline audit](docs/audit.md)

## Status and limitations

The automated suite validates recognition with synthetic landmarks, state transitions, camera loss/reconnect, action safety, macros, database recovery, profiles, virtual Retina/multi-display topology, API authentication/WebSocket behavior, service generation, and dashboard build. Physical camera/input validation still depends on permissions and devices present on the target Mac; `doctor` reports those separately. The app wrapper is unsigned and not notarized.

MIT licensed. Contributions should preserve the local-first design, loopback default, bounded execution, and reserved kill switch.
