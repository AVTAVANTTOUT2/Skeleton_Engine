"""Temporal false-positive filtering and global safety state."""

from __future__ import annotations

from dataclasses import dataclass

from gesture_command.domain import GestureDetection, RoutedGesture, SafetyMode


@dataclass(frozen=True, slots=True)
class GesturePolicy:
    confidence_threshold: float = 0.50
    dwell_ms: int = 350
    cooldown_ms: int = 700
    hysteresis: float = 0.08
    enabled: bool = True
    hand: str = "Any"
    #: Registry kind (static / dynamic / two_hand / custom / reserved). Tutorial
    #: feedback needs it to tell a pose you hold from a movement you perform.
    kind: str = "static"


@dataclass(slots=True)
class _GestureSlot:
    state: str = "idle"
    candidate_since: float = 0.0
    cooldown_until: float = 0.0
    peak_confidence: float = 0.0


class GestureStateMachine:
    """One independent state slot per gesture and physical track combination."""

    def __init__(self) -> None:
        self._slots: dict[tuple[str, tuple[str, ...]], _GestureSlot] = {}

    def update(self, detection: GestureDetection, policy: GesturePolicy) -> RoutedGesture:
        key = (detection.name, detection.track_ids)
        slot = self._slots.setdefault(key, _GestureSlot())
        now = detection.timestamp
        if not policy.enabled:
            self._slots.pop(key, None)
            return RoutedGesture(detection, False, 0.0, "disabled", "gesture disabled")
        if policy.hand != "Any" and str(detection.hand) != policy.hand:
            return RoutedGesture(detection, False, 0.0, "rejected", "wrong hand")
        if now < slot.cooldown_until:
            progress = 1 - (slot.cooldown_until - now) / max(policy.cooldown_ms / 1000, 1e-6)
            return RoutedGesture(detection, False, max(0.0, progress), "cooldown")
        enter_threshold = policy.confidence_threshold
        exit_threshold = max(0.0, enter_threshold - policy.hysteresis)
        required = exit_threshold if slot.state == "detecting" else enter_threshold
        if detection.confidence < required:
            slot.state = "idle"
            slot.candidate_since = 0.0
            slot.peak_confidence = 0.0
            return RoutedGesture(detection, False, 0.0, "idle", "below confidence")
        if slot.state != "detecting":
            slot.state = "detecting"
            slot.candidate_since = now
            slot.peak_confidence = detection.confidence
        else:
            slot.peak_confidence = max(slot.peak_confidence, detection.confidence)
        elapsed_ms = max(0.0, (now - slot.candidate_since) * 1000)
        progress = min(1.0, elapsed_ms / max(policy.dwell_ms, 1))
        if elapsed_ms < policy.dwell_ms:
            return RoutedGesture(detection, False, progress, "detecting")
        slot.state = "cooldown"
        slot.cooldown_until = now + policy.cooldown_ms / 1000
        slot.candidate_since = 0.0
        return RoutedGesture(detection, True, 1.0, "fired")

    def mark_missing(
        self, active_track_ids: set[str], now: float, grace_seconds: float = 0.2
    ) -> None:
        for key, slot in list(self._slots.items()):
            if not set(key[1]).issubset(active_track_ids) and (
                slot.state != "cooldown" or now > slot.cooldown_until + grace_seconds
            ):
                del self._slots[key]

    def reset(self) -> None:
        self._slots.clear()


class SafetyController:
    def __init__(
        self,
        *,
        start_armed: bool = False,
        arm_gesture: str = "open_palm",
        arm_dwell_ms: int = 700,
        disarm_gesture: str = "fist",
        disarm_dwell_ms: int = 600,
        stop_dwell_ms: int = 1000,
        disarm_confidence: float = 0.82,
    ):
        self.mode = SafetyMode.ARMED if start_armed else SafetyMode.DISARMED
        self.arm_gesture = arm_gesture
        self.arm_dwell_ms = arm_dwell_ms
        self.disarm_gesture = disarm_gesture
        self.disarm_dwell_ms = disarm_dwell_ms
        self.stop_dwell_ms = stop_dwell_ms
        self.disarm_confidence = disarm_confidence
        self._candidate: str | None = None
        self._candidate_since = 0.0
        self.last_reason = "startup"

    @property
    def actions_allowed(self) -> bool:
        return self.mode == SafetyMode.ARMED

    def pause(self, reason: str = "manual") -> None:
        self.mode = SafetyMode.PAUSED
        self.last_reason = reason
        self._reset_candidate()

    def arm(self, reason: str = "manual") -> None:
        self.mode = SafetyMode.ARMED
        self.last_reason = reason
        self._reset_candidate()

    def disarm(self, reason: str = "manual") -> None:
        self.mode = SafetyMode.DISARMED
        self.last_reason = reason
        self._reset_candidate()

    def update(self, detections: list[GestureDetection], now: float) -> str | None:
        stop = next((detection for detection in detections if detection.name == "stop"), None)
        if stop is not None:
            if self._held("stop", now, self.stop_dwell_ms):
                self.pause("STOP gesture")
                return "paused"
            return None
        desired: str | None = None
        dwell = 0
        if self.mode == SafetyMode.DISARMED and any(
            detection.name == self.arm_gesture for detection in detections
        ):
            desired, dwell = "arm", self.arm_dwell_ms
        elif self.mode == SafetyMode.ARMED and any(
            detection.name == self.disarm_gesture and detection.confidence >= self.disarm_confidence
            for detection in detections
        ):
            desired, dwell = "disarm", self.disarm_dwell_ms
        if desired is None:
            self._reset_candidate()
            return None
        if self._held(desired, now, dwell):
            if desired == "arm":
                self.arm("arming gesture")
                return "armed"
            self.disarm("disarming gesture")
            return "disarmed"
        return None

    def _held(self, name: str, now: float, dwell_ms: int) -> bool:
        if self._candidate != name:
            self._candidate = name
            self._candidate_since = now
            return False
        return (now - self._candidate_since) * 1000 >= dwell_ms

    def _reset_candidate(self) -> None:
        self._candidate = None
        self._candidate_since = 0.0
