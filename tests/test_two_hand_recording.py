from gesture_command.domain import Handedness
from gesture_command.gestures.recording import (
    RecordedGestureRecognizer,
    dtw_distance,
    normalize_sequence,
)
from gesture_command.gestures.static import StaticGestureRecognizer
from gesture_command.gestures.two_hand import CompositeRecognizer
from tests.helpers import make_hand


def test_reserved_two_fist_stop_and_configurable_combination() -> None:
    left = make_hand(set(), handedness=Handedness.LEFT, track_id="left-1")
    right = make_hand(set(), handedness=Handedness.RIGHT, track_id="right-1")
    static = StaticGestureRecognizer(ambiguity_margin=0)
    by_track = {left.track_id: static.recognize(left), right.track_id: static.recognize(right)}
    composite = CompositeRecognizer()
    composite.register("custom_combo", "left:fist+right:fist")
    results = composite.recognize([left, right], by_track)  # type: ignore[arg-type]
    assert {result.name for result in results} >= {"stop", "custom_combo"}


def test_recorded_gesture_is_translation_and_scale_normalized() -> None:
    sample = [
        make_hand({"index"}, timestamp=index * 0.05, translate=(index * 0.01, 0))
        for index in range(12)
    ]
    translated = [
        make_hand(
            {"index"}, timestamp=index * 0.06, translate=(0.2 + index * 0.015, 0.1), scale=1.4
        )
        for index in range(12)
    ]
    normalized_sample = normalize_sequence(sample)
    normalized_translated = normalize_sequence(translated)
    assert dtw_distance(normalized_sample, normalized_translated) < 0.08
    recognizer = RecordedGestureRecognizer(match_threshold=0.15)
    recognizer.add_sample("my_motion", sample)
    result = recognizer.recognize(translated)
    assert result is not None
    assert result.name == "my_motion"
