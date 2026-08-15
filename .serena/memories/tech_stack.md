# Tech stack
- Target: macOS on Apple Silicon, Python 3.11–3.12 for MediaPipe wheel compatibility.
- Existing baseline: MediaPipe Hand Landmarker, OpenCV capture, pynput/Quartz input injection.
- Planned/admin surface: FastAPI + WebSocket, SQLite via stdlib, static replaceable web frontend.
- Packaging: setuptools/pyproject; `gesture-command` console script; uv preferred for reproducible local environments.
- No root requirement; login service is a per-user LaunchAgent.