"""Declarative static gesture registry."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from gesture_command.domain import GestureDetection, HandObservation
from gesture_command.gestures.geometry import extension_scores, pinch_ratio

Detector = Callable[[HandObservation], float]


@dataclass(frozen=True, slots=True)
class GestureDefinition:
    name: str
    detector: Detector
    description: str
    confidence_threshold: float = 0.72
    dwell_ms: int = 350
    cooldown_ms: int = 700


def _pattern_detector(
    extended: Iterable[str], curled: Iterable[str], *, thumb_optional: bool = False
) -> Detector:
    extended_set = set(extended)
    curled_set = set(curled)

    def detect(hand: HandObservation) -> float:
        scores = extension_scores(hand)
        positive = [scores[name] for name in extended_set]
        negative = [
            1.0 - scores[name] for name in curled_set if not thumb_optional or name != "thumb"
        ]
        parts = positive + negative
        if not parts:
            return 0.0
        weakest = min(parts)
        average = sum(parts) / len(parts)
        return max(0.0, min(1.0, 0.65 * weakest + 0.35 * average))

    return detect


def _pinch(hand: HandObservation) -> float:
    ratio = pinch_ratio(hand)
    if ratio >= 0.65:
        return 0.0
    proximity = max(0.0, min(1.0, (0.65 - ratio) / 0.45))
    scores = extension_scores(hand)
    other_shape = (scores["middle"] + scores["ring"] + scores["pinky"]) / 3
    # A closed fist also parks the thumb tip against the index tip. Scoring that
    # purely on proximity made a fist and a pinch land within the ambiguity
    # margin of each other, so neither was ever reported. Gate on hand shape
    # instead of adding it as a small bonus: a pinch is not a fist.
    return max(0.0, min(1.0, proximity * (0.45 + 0.55 * other_shape)))


DEFAULT_DEFINITIONS: tuple[GestureDefinition, ...] = (
    GestureDefinition(
        "open_palm",
        _pattern_detector(("thumb", "index", "middle", "ring", "pinky"), ()),
        "All fingers extended",
    ),
    GestureDefinition(
        "fist",
        _pattern_detector((), ("thumb", "index", "middle", "ring", "pinky")),
        "All fingers curled",
    ),
    GestureDefinition(
        "thumbs_up",
        _pattern_detector(("thumb",), ("index", "middle", "ring", "pinky")),
        "Thumb extended, other fingers curled",
    ),
    GestureDefinition(
        "peace",
        _pattern_detector(("index", "middle"), ("ring", "pinky"), thumb_optional=True),
        "Index and middle fingers extended",
    ),
    GestureDefinition(
        "point",
        _pattern_detector(("index",), ("middle", "ring", "pinky"), thumb_optional=True),
        "Index finger extended",
    ),
    GestureDefinition("pinch", _pinch, "Thumb and index tips touching", 0.68, 180, 450),
    GestureDefinition(
        "three_fingers",
        _pattern_detector(("index", "middle", "ring"), ("pinky",), thumb_optional=True),
        "Index, middle, and ring fingers extended",
    ),
    GestureDefinition(
        "rock",
        _pattern_detector(("index", "pinky"), ("middle", "ring"), thumb_optional=True),
        "Index and little fingers extended",
    ),
)


class StaticGestureRecognizer:
    def __init__(
        self,
        definitions: Iterable[GestureDefinition] = DEFAULT_DEFINITIONS,
        ambiguity_margin: float = 0.06,
    ):
        self._definitions = {definition.name: definition for definition in definitions}
        self.ambiguity_margin = ambiguity_margin

    @property
    def definitions(self) -> tuple[GestureDefinition, ...]:
        return tuple(self._definitions.values())

    def register(self, definition: GestureDefinition) -> None:
        if not definition.name or definition.name in self._definitions:
            raise ValueError(f"gesture definition already exists: {definition.name}")
        self._definitions[definition.name] = definition

    def scores(self, hand: HandObservation) -> dict[str, float]:
        return {
            name: max(0.0, min(1.0, definition.detector(hand)))
            for name, definition in self._definitions.items()
        }

    def recognize(
        self, hand: HandObservation, thresholds: dict[str, float] | None = None
    ) -> GestureDetection | None:
        scores = self.scores(hand)
        ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
        if not ranked:
            return None
        name, confidence = ranked[0]
        threshold = (thresholds or {}).get(name, self._definitions[name].confidence_threshold)
        if confidence < threshold:
            return None
        if len(ranked) > 1 and confidence - ranked[1][1] < self.ambiguity_margin:
            return None
        return GestureDetection(
            name=name,
            confidence=confidence,
            hand=hand.handedness,
            track_ids=(hand.track_id,),
            timestamp=hand.timestamp,
            kind="static",
            # hand.confidence scores Left-vs-Right, not how well the pose matches.
            # Folding it into the gesture confidence applied the policy threshold a
            # second time against a smaller number, which put most gestures out of
            # reach; report it alongside instead.
            metadata={"raw_confidence": confidence, "hand_confidence": hand.confidence},
        )
