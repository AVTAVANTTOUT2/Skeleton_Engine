import math

import pytest

from gesture_command.gestures.dynamic import DynamicGestureRecognizer
from tests.helpers import make_hand


@pytest.mark.parametrize(
    ("name", "delta"),
    [
        ("swipe_right", (0.32, 0)),
        ("swipe_left", (-0.32, 0)),
        ("swipe_down", (0, 0.32)),
        ("swipe_up", (0, -0.32)),
    ],
)
def test_swipes(name: str, delta: tuple[float, float]) -> None:
    recognizer = DynamicGestureRecognizer()
    results = []
    for index in range(9):
        fraction = index / 8
        results.append(
            recognizer.update(
                make_hand(
                    {"thumb", "index", "middle", "ring", "pinky"},
                    timestamp=1 + index * 0.05,
                    translate=(delta[0] * fraction, delta[1] * fraction),
                )
            )
        )
    recognized = [result.name for result in results if result]
    assert name in recognized


def test_circle_clockwise() -> None:
    recognizer = DynamicGestureRecognizer()
    results = []
    for index in range(20):
        angle = index / 19 * 2 * math.pi
        results.append(
            recognizer.update(
                make_hand(
                    {"thumb", "index", "middle", "ring", "pinky"},
                    timestamp=1 + index * 0.04,
                    translate=(0.1 * math.cos(angle), 0.1 * math.sin(angle)),
                )
            )
        )
    recognized = [result.name for result in results if result]
    assert "circle_clockwise" in recognized


@pytest.mark.parametrize(
    ("name", "delta"),
    [("move_left_right", 0.32), ("move_right_left", -0.32)],
)
def test_deliberate_horizontal_movements(name: str, delta: float) -> None:
    recognizer = DynamicGestureRecognizer()
    results = [
        recognizer.update(
            make_hand(
                {"thumb", "index", "middle", "ring", "pinky"},
                timestamp=1 + index * 0.12,
                translate=(delta * index / 8, 0),
            )
        )
        for index in range(9)
    ]
    assert name in [result.name for result in results if result]


def test_push_by_normalized_palm_growth() -> None:
    recognizer = DynamicGestureRecognizer()
    results = []
    for index in range(10):
        results.append(
            recognizer.update(
                make_hand(set(), timestamp=1 + index * 0.05, scale=0.7 + index * 0.05)
            )
        )
    recognized = [result.name for result in results if result]
    assert "push" in recognized


def test_jitter_does_not_become_dynamic_gesture() -> None:
    recognizer = DynamicGestureRecognizer()
    results = []
    for index in range(25):
        jitter = 0.004 if index % 2 else -0.004
        results.append(
            recognizer.update(make_hand(set(), timestamp=1 + index * 0.03, translate=(jitter, 0)))
        )
    assert not any(results)
