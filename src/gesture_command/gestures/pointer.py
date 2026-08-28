"""Hand poses that cursor mode already consumes.

``MouseController`` reads raw hand shape, not recognised gestures, so the poses it
acts on stay invisible to the gesture policy. Dispatching them as discrete
gestures as well made every click fire a mapped action too — on the install this
was found on, every pinch-to-click also sent ``Browser · Close Tab``.
"""

from __future__ import annotations

from typing import Protocol


class PointerSettings(Protocol):
    enabled: bool


#: pinch -> left click, peace (index+middle extended) -> two-axis scroll.
POINTER_GESTURES = frozenset({"pinch", "peace"})


def pointer_reserved_gestures(settings: PointerSettings) -> set[str]:
    """Gestures cursor mode claims, and which must not also dispatch an action."""
    return set(POINTER_GESTURES) if settings.enabled else set()
