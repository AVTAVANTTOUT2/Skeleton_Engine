"""Per-gesture feedback for tutorial mode.

The recogniser answers one question — "which gesture is this?" — and throws the
reasoning away. Practising a gesture needs the reasoning: how close you were, and
which specific gate stopped you. This turns one frame of recognition internals
into a verdict per gesture.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

#: The pose fired an action this frame.
FIRED = "fired"
#: Recognised, counting down the dwell time. Keep holding.
HOLDING = "holding"
#: Recognised and dwelt, now in its cooldown window.
COOLDOWN = "cooldown"
#: Scoring within CLOSE_MARGIN of the threshold — a small adjustment away.
CLOSE = "close"
#: Scoring well under the threshold.
LOW = "low"
#: Best match, but the runner-up is too near to call.
AMBIGUOUS = "ambiguous"
#: Recognised, but the hand is moving too much to count as holding a pose.
MOVING = "moving"
#: Cursor mode already spends this pose on the click or the scroll.
RESERVED = "reserved"
#: Switched off in the gesture registry.
DISABLED = "disabled"
#: A movement gesture, waiting to be performed.
WAITING = "waiting"

CLOSE_MARGIN = 0.12
"""How far under the threshold still counts as 'nearly there'."""

ADVICE = {
    AMBIGUOUS: "Exaggerate the pose — it looks too much like {runner_up}.",
    CLOSE: "Almost. Hold the shape more distinctly.",
    LOW: "Not detected yet. Face your palm to the camera and hold the shape.",
    MOVING: "Recognised, but your hand is moving. Hold it still.",
    RESERVED: "Cursor mode uses this pose for {pointer_use}. Turn cursor mode off "
    "to map it, or pick another gesture.",
    DISABLED: "Switched off in the gesture registry.",
    HOLDING: "Got it — keep holding.",
    COOLDOWN: "Fired. Waiting out the cooldown.",
    FIRED: "Recognised.",
    WAITING: "Perform the movement in one clear stroke.",
}

POINTER_USE = {"pinch": "the left click", "peace": "scrolling"}


@dataclass(frozen=True, slots=True)
class StaticReading:
    """One static gesture's score for the current frame."""

    name: str
    score: float
    threshold: float
    enabled: bool = True


def static_verdict(
    reading: StaticReading,
    *,
    runner_up: tuple[str, float] | None,
    ambiguity_margin: float,
    stable: bool,
    reserved: bool,
    routed_state: str | None = None,
    fired: bool = False,
) -> dict[str, Any]:
    """Explain what the recogniser would do with this pose, and why."""
    verdict = _classify(
        reading,
        runner_up=runner_up,
        ambiguity_margin=ambiguity_margin,
        stable=stable,
        reserved=reserved,
        routed_state=routed_state,
        fired=fired,
    )
    template = ADVICE[verdict]
    return {
        "kind": "static",
        "score": round(reading.score, 3),
        "threshold": round(reading.threshold, 3),
        "verdict": verdict,
        "advice": template.format(
            runner_up=runner_up[0] if runner_up else "another pose",
            pointer_use=POINTER_USE.get(reading.name, "pointer control"),
        ),
    }


def _classify(
    reading: StaticReading,
    *,
    runner_up: tuple[str, float] | None,
    ambiguity_margin: float,
    stable: bool,
    reserved: bool,
    routed_state: str | None,
    fired: bool,
) -> str:
    if not reading.enabled:
        return DISABLED
    if fired:
        return FIRED
    # Reserved poses are still scored and still report FIRED above, because the
    # pointer really does act on them; they just never reach a mapped action.
    if reserved:
        return RESERVED
    if routed_state == "cooldown":
        return COOLDOWN
    if reading.score < reading.threshold:
        return CLOSE if reading.score >= reading.threshold - CLOSE_MARGIN else LOW
    if runner_up is not None and reading.score - runner_up[1] < ambiguity_margin:
        return AMBIGUOUS
    if not stable:
        return MOVING
    return HOLDING


def dynamic_verdict(
    name: str, *, enabled: bool, fired: bool, seconds_since_fired: float | None
) -> dict[str, Any]:
    """Movement gestures cannot be scored per frame — report recency instead."""
    if not enabled:
        verdict = DISABLED
    elif fired:
        verdict = FIRED
    elif seconds_since_fired is not None and seconds_since_fired < 2.0:
        verdict = COOLDOWN
    else:
        verdict = WAITING
    return {
        "kind": "dynamic",
        "verdict": verdict,
        "advice": ADVICE[verdict],
        "seconds_since_fired": (
            None if seconds_since_fired is None else round(seconds_since_fired, 2)
        ),
    }
