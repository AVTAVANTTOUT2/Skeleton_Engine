"""AVFoundation camera names with conservative OpenCV fallback probing."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class CameraDevice:
    index: int
    name: str
    unique_id: str | None = None
    connected: bool = True
    backend: str = "AVFoundation"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def list_cameras(max_devices: int = 8, *, probe: bool = True) -> list[CameraDevice]:
    devices = _avfoundation_devices()
    if devices:
        return devices
    if not probe:
        return []
    return _opencv_devices(max_devices)


def _avfoundation_devices() -> list[CameraDevice]:
    try:
        import AVFoundation

        media_type = AVFoundation.AVMediaTypeVideo
        device_types = [
            value
            for name in (
                "AVCaptureDeviceTypeBuiltInWideAngleCamera",
                "AVCaptureDeviceTypeExternalUnknown",
                "AVCaptureDeviceTypeContinuityCamera",
            )
            if (value := getattr(AVFoundation, name, None)) is not None
        ]
        discovery = AVFoundation.AVCaptureDeviceDiscoverySession
        session = discovery.discoverySessionWithDeviceTypes_mediaType_position_(
            device_types,
            media_type,
            AVFoundation.AVCaptureDevicePositionUnspecified,
        )
        return [
            CameraDevice(index, str(device.localizedName()), str(device.uniqueID()))
            for index, device in enumerate(session.devices())
        ]
    except Exception:
        return []


def _opencv_devices(max_devices: int) -> list[CameraDevice]:
    import cv2

    result: list[CameraDevice] = []
    backend = getattr(cv2, "CAP_AVFOUNDATION", getattr(cv2, "CAP_ANY", 0))
    for index in range(max(0, min(max_devices, 32))):
        capture = cv2.VideoCapture(index, backend)
        try:
            if capture.isOpened():
                result.append(CameraDevice(index, f"Camera {index}", backend="OpenCV/AVFoundation"))
        finally:
            capture.release()
    return result


def camera_authorization_status() -> str:
    try:
        import AVFoundation

        status = AVFoundation.AVCaptureDevice.authorizationStatusForMediaType_(
            AVFoundation.AVMediaTypeVideo
        )
        names = {
            AVFoundation.AVAuthorizationStatusNotDetermined: "not_determined",
            AVFoundation.AVAuthorizationStatusRestricted: "restricted",
            AVFoundation.AVAuthorizationStatusDenied: "denied",
            AVFoundation.AVAuthorizationStatusAuthorized: "authorized",
        }
        return names.get(status, "unknown")
    except Exception:
        return "unknown"


def camera_error_message(camera_error: str, authorization: str | None = None) -> str:
    """Name the permission problem instead of blaming the device.

    A camera that macOS has not authorised fails exactly like a missing one, and
    "camera 0 did not open" sends you looking for hardware faults that are not
    there. Attribution is per responsible process, so the same command works from
    a terminal that has been granted access and fails from one that has not.
    """
    status = camera_authorization_status() if authorization is None else authorization
    if status == "authorized":
        return f"CameraError: {camera_error}"
    remedy = {
        "not_determined": (
            "macOS has not been asked yet. Start the daemon from a terminal that "
            "already has camera access, and approve the prompt."
        ),
        "denied": (
            "Camera access is denied. Grant it in System Settings > Privacy & "
            "Security > Camera, then restart the daemon."
        ),
        "restricted": "Camera access is blocked by a system policy.",
    }.get(status, "Camera authorization status could not be read.")
    return f"CameraPermission ({status}): {remedy}"


def ensure_camera_authorization(*, timeout: float = 30.0) -> str:
    """Resolve camera TCC on the calling thread before OpenCV opens a device.

    OpenCV cannot present the authorization sheet from a worker thread. After the
    status is known, skip OpenCV's own prompt so capture threads stay quiet.
    """
    import os
    import time

    status = camera_authorization_status()
    if status == "not_determined":
        try:
            import AVFoundation
            from Foundation import (  # type: ignore[import-untyped]
                NSDate,
                NSDefaultRunLoopMode,
                NSRunLoop,
            )
        except Exception:
            return status

        outcome: dict[str, bool] = {}

        def _handler(granted: bool) -> None:
            outcome["granted"] = bool(granted)

        AVFoundation.AVCaptureDevice.requestAccessForMediaType_completionHandler_(
            AVFoundation.AVMediaTypeVideo, _handler
        )
        deadline = time.monotonic() + max(1.0, timeout)
        while "granted" not in outcome and time.monotonic() < deadline:
            NSRunLoop.currentRunLoop().runMode_beforeDate_(
                NSDefaultRunLoopMode, NSDate.dateWithTimeIntervalSinceNow_(0.1)
            )
        status = camera_authorization_status()
    if status in {"authorized", "denied", "restricted"}:
        os.environ.setdefault("OPENCV_AVFOUNDATION_SKIP_AUTH", "1")
    return status
