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
