from gesture_command.gestures import ContinuousChannel, ContinuousRecognizer
from tests.helpers import make_hand, pinch


def test_continuous_channel_dead_zone_and_smoothing() -> None:
    channel = ContinuousChannel("value", smoothing=0.5, dead_zone=0.05)
    assert channel.update(0.4, True) == 0.4
    assert channel.update(0.43, True) == 0.4
    assert channel.update(0.8, True) == 0.6000000000000001
    assert channel.update(0.1, False) == 0.6000000000000001


def test_continuous_recognizer_produces_bounded_geometric_values() -> None:
    recognizer = ContinuousRecognizer()
    open_hand = make_hand({"thumb", "index", "middle", "ring", "pinky"})
    pinched = pinch(open_hand)

    open_values = recognizer.update(open_hand)
    pinched_values = recognizer.update(pinched)

    assert set(open_values) == {
        "pinch_distance",
        "hand_rotation",
        "palm_height",
        "hand_spread",
        "fist_squeeze",
    }
    assert all(0.0 <= value <= 1.0 for value in pinched_values.values())
    assert pinched_values["pinch_distance"] < open_values["pinch_distance"]
