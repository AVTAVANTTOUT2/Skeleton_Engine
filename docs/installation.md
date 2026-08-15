# Installation on macOS

## Supported host

Skeleton Engine targets macOS 13+, Apple Silicon, and Python 3.11–3.12. M1 through M5 use the same arm64 dependency wheels. Intel is not an active target. Do not use the macOS system Python 3.13/3.14: MediaPipe's current wheel metadata limits this project to 3.12.

## Standard installation

Install `uv` and Node.js, clone the repository, then run:

```bash
./install.sh
```

The script creates `.venv`, installs the Python package, builds the dashboard, initializes SQLite, and downloads the Hand Landmarker model over HTTPS into `~/Library/Application Support/SkeletonEngine/models`. It does not need root.

To also create and load the per-user LaunchAgent:

```bash
./install.sh --service
```

Manual equivalent:

```bash
uv sync --locked --python 3.12
npm --prefix frontend run build
.venv/bin/gesture-command config show
.venv/bin/gesture-command model-install
.venv/bin/gesture-command service-install
```

For development dependencies use `uv sync --locked --extra dev --python 3.12`.

## macOS permissions

Open **System Settings → Privacy & Security**:

1. **Camera**: enable the terminal/Python host, or the built app wrapper, that launches Skeleton Engine.
2. **Accessibility**: enable the same executable host. This is required for cursor, click, scroll, and keyboard injection.
3. **Input Monitoring**: enable the same host for the global `Cmd+Shift+G` kill switch.
4. **Automation**: approve control of individual apps if macOS prompts when an AppleScript or window action first runs.
5. **Local Network** is not required for the default loopback-only API.

Permissions are identity/path sensitive. If the virtual environment is recreated, macOS may require Accessibility permission again. Do not add the LaunchAgent plist itself to Privacy settings; grant the Python executable it launches.

Verify with:

```bash
.venv/bin/gesture-command doctor
```

`doctor` distinguishes required failures from optional warnings and reports Python, dependencies, camera authorization/devices, Accessibility, display topology, model, database, API port, LaunchAgent, and macOS version.

## LaunchAgent

The service file is `~/Library/LaunchAgents/com.skeletonengine.agent.plist`. It launches after login, uses the repository virtual environment, keeps the daemon alive, and writes to `~/Library/Logs/SkeletonEngine`.

```bash
.venv/bin/gesture-command service-status
.venv/bin/gesture-command service-restart
.venv/bin/gesture-command service-uninstall
```

No root daemon is installed because camera and Accessibility APIs belong to the logged-in GUI session.

## Unsigned app wrapper

After installation:

```bash
make app
open dist/SkeletonEngine.app
```

This creates an unsigned menu-bar wrapper pointing at the checkout environment. It is suitable for local development, not redistribution. Developer ID signing and notarization require Apple credentials and are intentionally outside the repository.

## Uninstall

```bash
./uninstall.sh
```

This unloads the LaunchAgent and stops the daemon but preserves configuration. To erase all local state, manually remove `~/Library/Application Support/SkeletonEngine` after making a backup.
