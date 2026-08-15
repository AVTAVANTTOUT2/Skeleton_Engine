# Troubleshooting

Start with:

```bash
.venv/bin/gesture-command doctor
.venv/bin/gesture-command status
tail -n 100 "$HOME/Library/Logs/SkeletonEngine/daemon.log"
```

## Camera unavailable

Grant Camera permission to the actual launcher, close all apps using the camera, and rerun `doctor`. Select another detected index in Calibration. OBS Virtual Camera appears as a device even when OBS is not producing frames. Continuity Camera must first be visible as a normal AVFoundation device. The capture worker reconnects with backoff after temporary loss.

## MediaPipe/model error

Use Python 3.11 or 3.12 on arm64 and run `gesture-command model-install`. A partial/undersized model is rejected and replaced atomically. Check HTTPS access to Google's model storage. Do not copy an unknown `.task` file into the model directory.

## Cursor does not move

Accessibility permission is missing, the engine is paused/disarmed, the hand is outside the active zone, or safe reactivation is waiting for stable frames after hand loss. Hold an open palm to arm. Check the current mode and gesture in the dashboard.

## Too many false triggers

Enable Test Mode, increase gesture dwell and cooldown, raise confidence, increase hysteresis, lower the stability threshold, reduce the active zone, improve front lighting, and keep the hand roughly facing the camera. Do not weaken the arm/disarm or STOP gestures while calibrating.

## Retina or multiple displays

Cursor mapping uses Quartz logical point coordinates and supports negative display origins. If movement lands on the wrong monitor, verify the arrangement in macOS Display Settings and inspect `doctor` output. Per-monitor scale is reported; camera coordinates map to the full virtual desktop, not hardcoded pixels.

## API port occupied

The daemon fails before starting the engine and removes its PID/lock state. Stop the process using port 8766 or change the loopback port in settings. Public host values are rejected.

## LaunchAgent not starting

Run `gesture-command service-status`, validate that the checkout and `.venv/bin/gesture-command` still exist, then use `service-restart`. Reinstall the service after moving the repository. Logs are in `~/Library/Logs/SkeletonEngine`.

## Database corrupt or invalid import

On startup a corrupt database is moved aside with a timestamp and a fresh schema is created. Restore a known backup or use `gesture-command config import`. Imports validate their structure and run transactionally. Reset requires the exact CLI confirmation shown by `--help`.

## AppleScript/window action denied

Approve the Automation prompt for the launching executable and target application. Some sandboxed apps or custom window managers may reject System Events. Built-in Shortcuts are usually more reliable for app-specific automation.
