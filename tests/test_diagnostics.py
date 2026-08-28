"""Tutorial diagnostics: a durable record of where a gesture stopped.

The live coaching stream says what is happening right now. It cannot answer "I
tried thirty times and nothing happened — why?", which needs the measurements
kept after the fact.
"""

from __future__ import annotations

from gesture_command.gestures.diagnostics import Trace, TraceLog
from gesture_command.gestures.dynamic import DynamicGestureRecognizer
from tests.helpers import make_hand

FRAME = 1 / 17.0


def lower_the_hand(drop: float, seconds: float) -> DynamicGestureRecognizer:
    """Track a hand for a while, then lower it over `seconds`."""
    recognizer = DynamicGestureRecognizer()
    timestamp = 0.0
    for _ in range(26):
        recognizer.update(make_hand({"index", "middle"}, timestamp=timestamp))
        timestamp += FRAME
    steps = max(5, int(seconds * 17.0))
    for step in range(steps):
        recognizer.update(
            make_hand(
                {"index", "middle"},
                timestamp=timestamp,
                translate=(0.0, drop / steps * step),
            )
        )
        timestamp += FRAME
    return recognizer


def test_motion_measurement_is_reported_after_a_stroke() -> None:
    recognizer = lower_the_hand(0.35, 0.5)
    measured = recognizer.last_linear
    assert measured is not None
    for key in ("duration", "displacement", "linearity", "speed", "peak_speed", "outcome"):
        assert key in measured, key


def test_measurement_shows_why_a_natural_stroke_became_a_swipe() -> None:
    """The user lowering a hand at a normal pace gets swipe_down, not lower_hand.

    Without this recorded, the only visible symptom is "brightness never changes".
    """
    recognizer = lower_the_hand(0.35, 0.5)
    measured = recognizer.last_linear
    assert measured is not None
    assert measured["outcome"] == "swipe_down"
    # The stroke as a whole is *slower* than the swipe threshold; it is the burst
    # inside it that wins. Reporting only the average would make the verdict look
    # arbitrary, so the peak has to be recorded next to it.
    assert measured["speed"] < measured["swipe_speed_threshold"]
    assert measured["peak_speed"] > measured["swipe_speed_threshold"]
    assert measured["won_in_subwindow"] is True


def test_measurement_reports_the_gate_that_rejected_a_stroke() -> None:
    """A small movement is rejected on displacement, and says so."""
    recognizer = lower_the_hand(0.05, 0.5)
    measured = recognizer.last_linear
    assert measured is not None
    assert measured["outcome"] is None
    assert measured["rejected_by"] == "displacement"


def test_trace_log_keeps_the_most_recent_entries() -> None:
    log = TraceLog(capacity=3)
    for index in range(5):
        log.add(Trace(at=float(index), gesture="swipe_up", kind="dynamic", stage="no_mapping"))
    stages = [entry["at"] for entry in log.entries()]
    assert stages == [2.0, 3.0, 4.0]


def test_trace_log_returns_newest_first_and_respects_limit() -> None:
    log = TraceLog(capacity=10)
    for index in range(5):
        log.add(Trace(at=float(index), gesture="peace", kind="static", stage="reserved"))
    newest = log.entries(limit=2, newest_first=True)
    assert [entry["at"] for entry in newest] == [4.0, 3.0]


def test_trace_carries_its_detail() -> None:
    log = TraceLog()
    log.add(
        Trace(
            at=1.0,
            gesture="lower_hand",
            kind="dynamic",
            stage="outranked",
            detail={"won": "swipe_down", "speed": 0.7},
        )
    )
    entry = log.entries()[0]
    assert entry["gesture"] == "lower_hand"
    assert entry["stage"] == "outranked"
    assert entry["detail"]["won"] == "swipe_down"
