from gesture_command.config_models import MouseSettings
from gesture_command.domain import HandObservation
from gesture_command.macos.screens import DisplayInfo, ScreenTopology
from gesture_command.mouse import MouseController
from tests.helpers import FakePlatform, make_hand, pinch


class MultiDisplayProvider:
    def displays(self):
        return [
            DisplayInfo(1, "Main Retina", 0, 0, 1440, 900, 2880, 1800, 2, True),
            DisplayInfo(2, "Left", -1920, 0, 1920, 1080, 1920, 1080, 1, False),
        ]


def at(hand: HandObservation, timestamp: float) -> HandObservation:
    return HandObservation(
        hand.landmarks, hand.handedness, hand.confidence, timestamp, hand.track_id
    )


def activated(controller: MouseController):
    open_hand = make_hand({"thumb", "index", "middle", "ring", "pinky"})
    controller.update(at(open_hand, 1.0))
    controller.update(at(open_hand, 1.3))
    return open_hand


def test_retina_and_negative_origin_topology_maps_full_virtual_desktop() -> None:
    topology = ScreenTopology(provider=MultiDisplayProvider())
    assert topology.virtual_bounds == (-1920, 0, 3360, 1080)
    assert topology.primary.scale == 2


def test_click_drag_scroll_and_hand_loss_release() -> None:
    topology = ScreenTopology(provider=MultiDisplayProvider())
    platform = FakePlatform(topology)
    settings = MouseSettings(
        smoothing=1,
        tremor_window=1,
        prediction_ms=0,
        drag_hold_ms=200,
        hand_loss_release_ms=100,
    )
    controller = MouseController(platform, settings, topology)
    open_hand = activated(controller)
    controller.update(at(pinch(open_hand), 1.4))
    controller.update(at(open_hand, 1.5))
    assert ("click", "left", 1) in platform.calls
    controller.update(at(pinch(open_hand), 2.0))
    controller.update(at(pinch(open_hand), 2.25))
    assert ("down", "left") in platform.calls
    controller.update(at(open_hand, 2.4))
    assert ("up", "left") in platform.calls
    controller.update(at(pinch(open_hand), 3.0))
    controller.update(at(pinch(open_hand), 3.3))
    controller.on_no_hand(3.5)
    assert platform.calls[-1] == ("release_all",)


def test_two_finger_motion_scrolls_both_axes() -> None:
    topology = ScreenTopology(provider=MultiDisplayProvider())
    platform = FakePlatform(topology)
    controller = MouseController(platform, MouseSettings(), topology)
    peace = make_hand({"index", "middle"})
    controller.update(at(make_hand({"thumb", "index", "middle", "ring", "pinky"}), 1))
    controller.update(at(make_hand({"thumb", "index", "middle", "ring", "pinky"}), 1.3))
    controller.update(at(peace, 1.4))
    moved = make_hand({"index", "middle"}, translate=(0.04, 0.05))
    controller.update(at(moved, 1.5))
    assert any(call[0] == "scroll" and call[1] and call[2] for call in platform.calls)
