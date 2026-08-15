"""Two-hand combinations and the non-overridable STOP gesture."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from gesture_command.domain import GestureDetection, Handedness, HandObservation
from gesture_command.gestures.geometry import palm_center


@dataclass(frozen=True, slots=True)
class HandCombination:
    name: str
    left: str
    right: str


class CompositeRecognizer:
    def __init__(self) -> None:
        self._combinations: dict[str, HandCombination] = {}
        self._distance_history: deque[tuple[float, float]] = deque(maxlen=30)

    def register(self, name: str, expression: str) -> None:
        values: dict[str, str] = {}
        for part in expression.lower().replace(" ", "").split("+"):
            side, separator, gesture = part.partition(":")
            if not separator or side not in {"left", "right"} or not gesture:
                raise ValueError("combination must look like left:fist+right:open_palm")
            values[side] = gesture
        if set(values) != {"left", "right"}:
            raise ValueError("combination requires both left and right hands")
        self._combinations[name] = HandCombination(name, values["left"], values["right"])

    def clear_registered(self) -> None:
        self._combinations.clear()

    def recognize(
        self,
        hands: list[HandObservation],
        static_by_track: dict[str, GestureDetection],
    ) -> list[GestureDetection]:
        by_side = {hand.handedness: hand for hand in hands}
        left = by_side.get(Handedness.LEFT)
        right = by_side.get(Handedness.RIGHT)
        if left is None or right is None:
            self._distance_history.clear()
            return []
        left_name = static_by_track.get(left.track_id)
        right_name = static_by_track.get(right.track_id)
        results: list[GestureDetection] = []
        timestamp = max(left.timestamp, right.timestamp)
        track_ids = (left.track_id, right.track_id)
        if left_name and right_name and left_name.name == right_name.name == "fist":
            results.append(
                GestureDetection(
                    "stop",
                    min(left_name.confidence, right_name.confidence),
                    "Both",
                    track_ids,
                    timestamp,
                    "reserved",
                )
            )
        for combination in self._combinations.values():
            if (
                left_name
                and right_name
                and left_name.name == combination.left
                and right_name.name == combination.right
            ):
                results.append(
                    GestureDetection(
                        combination.name,
                        min(left_name.confidence, right_name.confidence),
                        "Both",
                        track_ids,
                        timestamp,
                        "two_hand",
                    )
                )
        left_center, right_center = palm_center(left), palm_center(right)
        distance = (
            (left_center[0] - right_center[0]) ** 2 + (left_center[1] - right_center[1]) ** 2
        ) ** 0.5
        self._distance_history.append((timestamp, distance))
        while self._distance_history and timestamp - self._distance_history[0][0] > 0.9:
            self._distance_history.popleft()
        if len(self._distance_history) >= 6:
            duration = timestamp - self._distance_history[0][0]
            change = distance - self._distance_history[0][1]
            if 0.25 <= duration <= 0.9 and change >= 0.18:
                results.append(
                    GestureDetection(
                        "two_hands_spread",
                        min(0.97, 0.65 + change),
                        "Both",
                        track_ids,
                        timestamp,
                        "two_hand",
                        {"distance_change": change},
                    )
                )
                self._distance_history.clear()
        return results
