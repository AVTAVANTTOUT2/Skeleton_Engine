"""A durable record of where each gesture stopped on its way to an action.

The coaching stream answers "what is happening right now". It cannot answer "I
tried this thirty times and nothing happened — why?", because nothing survives
the frame it was computed in. A gesture can be lost at any of a dozen gates —
stability, confidence, ambiguity, motion geometry, dwell, cooldown, the safety
mode, a pose the pointer already owns, or simply having no mapping — and from
the outside every one of them looks identical: nothing happens.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any

#: Recognised and dispatched to an action.
DISPATCHED = "dispatched"
#: Recognised and fired, but no mapping exists in the active profile.
NO_MAPPING = "no_mapping"
#: Fired, but the engine is disarmed so nothing may run.
NOT_ARMED = "not_armed"
#: Cursor mode owns this pose (click / scroll), so it never reaches a mapping.
RESERVED = "reserved"
#: Recognised but still counting down its dwell time.
DWELL = "dwell"
#: Recognised but inside the cooldown that follows its last firing.
COOLDOWN = "cooldown"
#: Scored under the confidence policy.
BELOW_CONFIDENCE = "below_confidence"
#: A movement was measured but no gesture came out of it.
MOTION_REJECTED = "motion_rejected"
#: A movement produced a different gesture than the one being practised.
OUTRANKED = "outranked"
#: Test mode is on, so the action was resolved but deliberately not executed.
TEST_MODE = "test_mode"


@dataclass(frozen=True, slots=True)
class Trace:
    at: float
    gesture: str
    kind: str
    stage: str
    detail: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "at": self.at,
            "gesture": self.gesture,
            "kind": self.kind,
            "stage": self.stage,
            "detail": dict(self.detail),
        }


class TraceLog:
    """Bounded, newest-wins history of gesture outcomes.

    Bounded on purpose: this is written from the vision loop at frame rate, so it
    must never grow without limit nor touch the database on the hot path.
    """

    def __init__(self, capacity: int = 500):
        self._entries: deque[Trace] = deque(maxlen=capacity)

    def add(self, trace: Trace) -> None:
        self._entries.append(trace)

    def clear(self) -> None:
        self._entries.clear()

    def entries(
        self, limit: int | None = None, *, newest_first: bool = False
    ) -> list[dict[str, Any]]:
        items = list(self._entries)
        if newest_first:
            items.reverse()
        if limit is not None:
            items = items[:limit] if newest_first else items[-limit:]
        return [item.to_dict() for item in items]
