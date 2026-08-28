"""Tutorial-mode feedback must name the gate that actually stopped the gesture."""

from __future__ import annotations

from gesture_command.gestures.coaching import (
    AMBIGUOUS,
    CLOSE,
    COOLDOWN,
    DISABLED,
    FIRED,
    HOLDING,
    LOW,
    MOVING,
    RESERVED,
    WAITING,
    StaticReading,
    dynamic_verdict,
    static_verdict,
)


def verdict(reading: StaticReading, **kwargs: object) -> str:
    defaults: dict[str, object] = {
        "runner_up": None,
        "ambiguity_margin": 0.06,
        "stable": True,
        "reserved": False,
    }
    return static_verdict(reading, **{**defaults, **kwargs})["verdict"]  # type: ignore[arg-type]


def test_a_clean_pose_is_reported_as_holding() -> None:
    assert verdict(StaticReading("peace", 0.90, 0.70)) == HOLDING


def test_a_pose_just_under_threshold_is_close_not_absent() -> None:
    assert verdict(StaticReading("peace", 0.64, 0.70)) == CLOSE


def test_a_pose_far_under_threshold_is_low() -> None:
    assert verdict(StaticReading("peace", 0.20, 0.70)) == LOW


def test_a_near_tie_is_reported_as_ambiguous() -> None:
    assert verdict(StaticReading("fist", 0.81, 0.70), runner_up=("pinch", 0.80)) == AMBIGUOUS


def test_a_recognised_pose_on_a_moving_hand_says_hold_still() -> None:
    assert verdict(StaticReading("peace", 0.90, 0.70), stable=False) == MOVING


def test_a_pointer_pose_is_reported_as_reserved() -> None:
    assert verdict(StaticReading("pinch", 0.95, 0.75), reserved=True) == RESERVED


def test_reserved_advice_names_what_the_pointer_uses_it_for() -> None:
    reading = StaticReading("pinch", 0.95, 0.75)
    advice = static_verdict(
        reading, runner_up=None, ambiguity_margin=0.06, stable=True, reserved=True
    )["advice"]
    assert "left click" in advice


def test_ambiguous_advice_names_the_confusable_gesture() -> None:
    advice = static_verdict(
        StaticReading("fist", 0.81, 0.70),
        runner_up=("pinch", 0.80),
        ambiguity_margin=0.06,
        stable=True,
        reserved=False,
    )["advice"]
    assert "pinch" in advice


def test_a_disabled_gesture_reports_disabled_over_everything_else() -> None:
    assert verdict(StaticReading("peace", 0.95, 0.70, enabled=False), reserved=True) == DISABLED


def test_firing_wins_over_every_other_verdict() -> None:
    assert verdict(StaticReading("peace", 0.90, 0.70), fired=True, stable=False) == FIRED


def test_cooldown_is_surfaced_so_practice_does_not_look_broken() -> None:
    assert verdict(StaticReading("peace", 0.90, 0.70), routed_state="cooldown") == COOLDOWN


def test_movement_gestures_report_waiting_until_performed() -> None:
    assert (
        dynamic_verdict("swipe_left", enabled=True, fired=False, seconds_since_fired=None)[
            "verdict"
        ]
        == WAITING
    )


def test_movement_gestures_report_firing() -> None:
    assert (
        dynamic_verdict("swipe_left", enabled=True, fired=True, seconds_since_fired=0.0)["verdict"]
        == FIRED
    )


def test_a_recently_fired_movement_gesture_reports_cooldown() -> None:
    assert (
        dynamic_verdict("swipe_left", enabled=True, fired=False, seconds_since_fired=0.5)["verdict"]
        == COOLDOWN
    )
