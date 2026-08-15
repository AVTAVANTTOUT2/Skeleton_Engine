# Tech stack
- Target: macOS 13+ on Apple Silicon, Python 3.11–3.12.
- Vision: MediaPipe Hand Landmarker pinned to >=0.10.31,<1 (validated with 0.10.35) and opencv-python >=4.10,<5. MediaPipe 1.0.1 aborts in DrishtiMetalHelper on the validated M4 host; opencv-contrib-python 5.0.0.93 shipped only cv2 stubs in this environment.
- macOS: PyObjC Cocoa, AVFoundation, Quartz plus pynput. AVFoundation must be an explicit dependency for camera names/authorization.
- Service/API: FastAPI + WebSocket, SQLite stdlib persistence, Uvicorn daemon, per-user LaunchAgent.
- Frontend: dependency-free static HTML/CSS/JavaScript built with Node; output is packaged under gesture_command/web.
- Packaging: setuptools/pyproject with uv.lock; gesture-command console script. No root required.
- The versioned MediaPipe model is HTTPS-downloaded atomically and validated against pinned SHA-256 fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1.