"""Regressions for gestures that could never fire on real hardware.

Every test here encodes a defect observed on a live macOS install where the only
gesture that ever reached an action was ``pinch``: the event log held 28 pinch
firings, one ``wrist_rotate`` and one ``circle_counterclockwise`` out of 30 rows,
and no swipe at all despite four swipes being mapped.
"""

from __future__ import annotations

import math
import random
from dataclasses import replace

from gesture_command.config_models import RuntimeSettings
from gesture_command.domain import GestureDetection, Handedness, HandObservation
from gesture_command.gestures.dynamic import DynamicGestureRecognizer
from gesture_command.gestures.geometry import mean_landmark_motion
from gesture_command.gestures.state import GesturePolicy, GestureStateMachine
from gesture_command.gestures.static import StaticGestureRecognizer
from tests.helpers import make_hand, pinch

TRACKING_FPS = 17.0
FRAME = 1 / TRACKING_FPS


def jittered(hand: HandObservation, pixels: float, rng: random.Random) -> HandObservation:
    """Reproduce MediaPipe landmark noise, expressed in pixels of a 640px-wide frame."""
    sigma = pixels / 640.0
    landmarks = tuple(
        (x + rng.gauss(0, sigma), y + rng.gauss(0, sigma), z) for x, y, z in hand.landmarks
    )
    return replace(hand, landmarks=landmarks)


def test_static_confidence_is_independent_of_handedness_score() -> None:
    """``hand.confidence`` scores Left-vs-Right, not gesture quality.

    Multiplying it into the gesture confidence silently attenuated every
    detection, so the policy threshold applied to the recogniser was applied a
    second time against a smaller number.
    """
    recognizer = StaticGestureRecognizer(ambiguity_margin=0)
    fingers = {"index", "middle"}
    certain = recognizer.recognize(make_hand(fingers))
    unsure = recognizer.recognize(replace(make_hand(fingers), confidence=0.80))
    assert certain is not None
    assert unsure is not None
    assert unsure.confidence == certain.confidence


def test_clear_pose_fires_when_handedness_score_is_moderate() -> None:
    """A textbook peace sign must survive the recogniser *and* the state machine."""
    recognizer = StaticGestureRecognizer(ambiguity_margin=0)
    states = GestureStateMachine()
    policy = GesturePolicy(confidence_threshold=0.75, dwell_ms=350, cooldown_ms=700)
    fired = False
    for step in range(20):
        hand = replace(
            make_hand({"index", "middle"}, timestamp=step * FRAME),
            confidence=0.85,
        )
        detection = recognizer.recognize(hand, {"peace": 0.75})
        assert detection is not None, f"peace not recognised at frame {step}"
        fired = fired or states.update(detection, policy).fired
    assert fired, "a held peace sign never cleared the confidence policy"


def test_swipe_fires_while_hand_is_continuously_tracked() -> None:
    """Swipes are only ever performed by a hand that is already on camera.

    The linear recogniser measured duration across its whole 1.4s history, so a
    continuously tracked hand always reported >0.9s and fell through to the slow
    ``move_left_right`` branch, which no profile maps.
    """
    recognizer = DynamicGestureRecognizer()
    timestamp = 0.0
    for step in range(26):  # ~1.5s of holding the cursor steady
        recognizer.update(make_hand({"index"}, timestamp=timestamp, translate=(0.002 * step, 0.0)))
        timestamp += FRAME
    names = []
    for step in range(10):  # then a deliberate swipe to the right
        detection = recognizer.update(
            make_hand({"index"}, timestamp=timestamp, translate=(0.05 + step * 0.05, 0.0))
        )
        if detection is not None:
            names.append(detection.name)
        timestamp += FRAME
    assert "swipe_right" in names, f"expected swipe_right, recognised {names}"


def test_returning_the_hand_after_a_swipe_does_not_fire_the_opposite_swipe() -> None:
    """You have to bring your hand back, and that return stroke is a swipe too.

    Per-name cooldowns let ``swipe_right`` be undone by the ``swipe_left`` of the
    hand travelling home, so a mapped pair of actions cancelled out.
    """
    recognizer = DynamicGestureRecognizer()
    timestamp = 0.0
    names = []
    for step in range(10):  # swipe right
        detection = recognizer.update(
            make_hand({"index"}, timestamp=timestamp, translate=(step * 0.05, 0.0))
        )
        if detection:
            names.append(detection.name)
        timestamp += FRAME
    for step in range(10):  # and back to where it started
        detection = recognizer.update(
            make_hand({"index"}, timestamp=timestamp, translate=(0.45 - step * 0.05, 0.0))
        )
        if detection:
            names.append(detection.name)
        timestamp += FRAME
    assert names == ["swipe_right"], f"the return stroke also fired: {names}"


def test_repeated_swipes_in_the_same_direction_still_fire() -> None:
    """Suppressing the return stroke must not cost us 'next tab, next tab'."""
    recognizer = DynamicGestureRecognizer()
    timestamp = 0.0
    names = []
    for _ in range(3):
        for step in range(10):  # swipe right
            detection = recognizer.update(
                make_hand({"index"}, timestamp=timestamp, translate=(step * 0.05, 0.0))
            )
            if detection:
                names.append(detection.name)
            timestamp += FRAME
        for step in range(10):  # hand travels home
            detection = recognizer.update(
                make_hand({"index"}, timestamp=timestamp, translate=(0.45 - step * 0.05, 0.0))
            )
            if detection:
                names.append(detection.name)
            timestamp += FRAME
    assert names == ["swipe_right"] * 3, names


def test_closed_fist_is_not_reported_as_pinch() -> None:
    """A fist puts the thumb tip next to the index tip, which scored as a pinch.

    That made the disarm gesture fire a click and, on this install, a mapped
    ``Close Tab``.
    """
    recognizer = StaticGestureRecognizer(ambiguity_margin=0)
    fist = pinch(make_hand(set()))  # thumb tip touching a *curled* index tip
    detection = recognizer.recognize(fist)
    assert detection is not None
    assert detection.name == "fist"


def test_pinch_still_recognised_with_index_extended() -> None:
    """The fist fix must not cost us the real pinch."""
    recognizer = StaticGestureRecognizer(ambiguity_margin=0)
    detection = recognizer.recognize(pinch(make_hand({"index", "middle", "ring", "pinky"})))
    assert detection is not None
    assert detection.name == "pinch"


def test_stability_gate_accepts_a_held_pose() -> None:
    """Holding a pose still must count as stable despite tracker noise."""
    threshold = RuntimeSettings().safety.stability_threshold
    rng = random.Random(7)
    pose = make_hand({"index", "middle"})
    motions = []
    previous = jittered(pose, 1.5, rng)
    for _ in range(200):
        current = jittered(pose, 1.5, rng)
        motions.append(mean_landmark_motion(previous, current))
        previous = current
    typical = sum(motions) / len(motions)
    assert typical <= threshold, (
        f"a motionless hand measures {typical:.3f} but the gate only allows {threshold}"
    )


def test_stability_gate_still_rejects_a_swipe() -> None:
    """The gate must keep separating 'holding a pose' from 'moving the hand'."""
    threshold = RuntimeSettings().safety.stability_threshold
    rng = random.Random(7)
    motions = []
    previous = jittered(make_hand({"index", "middle"}), 1.5, rng)
    for step in range(1, 12):  # a deliberate swipe across the frame
        current = jittered(make_hand({"index", "middle"}, translate=(0.045 * step, 0.0)), 1.5, rng)
        motions.append(mean_landmark_motion(previous, current))
        previous = current
    typical = sum(motions) / len(motions)
    assert typical > threshold, f"a swipe measures {typical:.3f}, inside the stability gate"


def test_dynamic_confidence_is_independent_of_handedness_score() -> None:
    """Same attenuation defect on the trajectory recogniser."""

    def run(handedness_score: float) -> GestureDetection | None:
        recognizer = DynamicGestureRecognizer()
        result = None
        for step in range(10):
            hand = replace(
                make_hand({"index"}, timestamp=step * FRAME, translate=(step * 0.05, 0.0)),
                confidence=handedness_score,
            )
            result = recognizer.update(hand) or result
        return result

    certain, unsure = run(0.99), run(0.80)
    assert certain is not None
    assert unsure is not None
    assert math.isclose(certain.confidence, unsure.confidence)


def test_handedness_score_is_still_reported_in_metadata() -> None:
    """Dropping the multiplication must not discard the signal entirely."""
    recognizer = StaticGestureRecognizer(ambiguity_margin=0)
    detection = recognizer.recognize(replace(make_hand({"index", "middle"}), confidence=0.80))
    assert detection is not None
    assert detection.metadata["hand_confidence"] == 0.80


def test_reserved_pointer_gestures_are_listed_when_mouse_is_enabled() -> None:
    """Cursor mode consumes pinch (click) and index+middle (scroll).

    Dispatching them as discrete gestures too fired an action on every click.
    """
    from gesture_command.gestures import pointer_reserved_gestures

    settings = RuntimeSettings()
    settings.mouse.enabled = True
    assert pointer_reserved_gestures(settings.mouse) == {"pinch", "peace"}
    settings.mouse.enabled = False
    assert pointer_reserved_gestures(settings.mouse) == set()


def test_handedness_of_detection_is_preserved() -> None:
    recognizer = StaticGestureRecognizer(ambiguity_margin=0)
    detection = recognizer.recognize(make_hand({"index", "middle"}, handedness=Handedness.LEFT))
    assert detection is not None
    assert detection.hand is Handedness.LEFT
