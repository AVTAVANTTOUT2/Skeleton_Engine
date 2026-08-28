from gesture_command.domain import GestureDetection, Handedness, SafetyMode
from gesture_command.gestures.state import GesturePolicy, GestureStateMachine, SafetyController


def detection(name: str, timestamp: float, confidence: float = 0.9, tracks=("right-1",)):
    return GestureDetection(name, confidence, Handedness.RIGHT, tracks, timestamp)


def test_per_gesture_dwell_hysteresis_and_cooldown_are_independent() -> None:
    machine = GestureStateMachine()
    policy = GesturePolicy(0.8, 300, 500, 0.1)
    assert not machine.update(detection("peace", 1.0), policy).fired
    assert not machine.update(detection("peace", 1.2, 0.72), policy).fired
    assert machine.update(detection("peace", 1.31, 0.75), policy).fired
    assert machine.update(detection("peace", 1.4), policy).state == "cooldown"
    # A different gesture has a separate slot and is not blocked by peace's cooldown.
    assert machine.update(detection("rock", 1.4), GesturePolicy(0.8, 0, 500, 0.1)).fired


def test_safety_arms_disarms_and_stop_bypasses_mode() -> None:
    safety = SafetyController(arm_dwell_ms=300, disarm_dwell_ms=300, stop_dwell_ms=500)
    assert safety.mode == SafetyMode.DISARMED
    assert safety.update([detection("open_palm", 1)], 1) is None
    assert safety.update([detection("open_palm", 1.31)], 1.31) == "armed"
    assert safety.mode == SafetyMode.ARMED
    assert safety.update([detection("fist", 2)], 2) is None
    assert safety.update([detection("fist", 2.31)], 2.31) == "disarmed"
    safety.arm()
    stop = detection("stop", 3, tracks=("left-1", "right-1"))
    assert safety.update([stop], 3) is None
    assert safety.update([detection("stop", 3.51, tracks=stop.track_ids)], 3.51) == "paused"
    assert safety.mode == SafetyMode.PAUSED


def test_safety_ignores_low_confidence_disarm_gesture() -> None:
    safety = SafetyController(
        arm_dwell_ms=0,
        disarm_dwell_ms=0,
        disarm_confidence=0.85,
    )
    safety.arm()
    assert safety.update([detection("fist", 1.0, confidence=0.7)], 1.0) is None
    assert safety.mode == SafetyMode.ARMED
    assert safety.update([detection("fist", 1.1, confidence=0.9)], 1.1) is None
    assert safety.update([detection("fist", 1.1001, confidence=0.9)], 1.1001) == "disarmed"
