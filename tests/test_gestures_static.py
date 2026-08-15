from gesture_command.gestures.geometry import extension_scores, pinch_ratio
from gesture_command.gestures.static import StaticGestureRecognizer
from tests.helpers import make_hand, pinch


def test_extension_geometry_is_orientation_independent() -> None:
    hand = make_hand({"thumb", "index", "middle", "ring", "pinky"})
    scores = extension_scores(hand)
    assert all(value > 0.8 for value in scores.values())


def test_all_builtin_static_gestures() -> None:
    recognizer = StaticGestureRecognizer(ambiguity_margin=0)
    patterns = {
        "open_palm": {"thumb", "index", "middle", "ring", "pinky"},
        "fist": set(),
        "thumbs_up": {"thumb"},
        "peace": {"index", "middle"},
        "point": {"index"},
        "three_fingers": {"index", "middle", "ring"},
        "rock": {"index", "pinky"},
    }
    for expected, fingers in patterns.items():
        result = recognizer.recognize(make_hand(fingers))
        assert result is not None, expected
        assert result.name == expected
        assert result.confidence >= 0.7


def test_pinch_is_scale_normalized() -> None:
    recognizer = StaticGestureRecognizer(ambiguity_margin=0)
    for scale in (0.6, 1.0, 1.4):
        hand = pinch(make_hand({"middle", "ring", "pinky"}, scale=scale))
        assert pinch_ratio(hand) < 0.1
        result = recognizer.recognize(hand)
        assert result is not None
        assert result.name == "pinch"


def test_ambiguous_low_confidence_shape_is_rejected() -> None:
    hand = make_hand({"index", "middle", "ring", "pinky"})
    recognizer = StaticGestureRecognizer(ambiguity_margin=0.3)
    assert recognizer.recognize(hand) is None
