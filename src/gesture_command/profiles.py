"""Application profile and small typed rule resolver."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any, Protocol

from gesture_command.domain import GestureDetection


class ProfileRepository(Protocol):
    def list_profiles(self) -> list[dict[str, Any]]: ...
    def get_action(self, action_id: int) -> dict[str, Any] | None: ...


@dataclass(frozen=True, slots=True)
class RuleContext:
    application: str | None
    bundle_id: str | None
    hand: str
    mode: str
    previous_gesture: str | None = None
    screen: int | None = None
    now: dt.datetime | None = None


class ProfileRouter:
    def __init__(self, repository: ProfileRepository):
        self.repository = repository
        self._profiles: list[dict[str, Any]] = []
        self._previous_gesture: str | None = None
        self.reload()

    def reload(self) -> None:
        self._profiles = self.repository.list_profiles()

    def route(
        self,
        detection: GestureDetection,
        *,
        application: str | None,
        bundle_id: str | None,
        mode: str,
        screen: int | None = None,
    ) -> dict[str, Any] | None:
        context = RuleContext(
            application,
            bundle_id,
            str(detection.hand),
            mode,
            self._previous_gesture,
            screen,
        )
        matching = [
            profile for profile in self._profiles if self._matches_profile(profile, context)
        ]
        matching.sort(
            key=lambda profile: (profile["name"] != "Global", profile["priority"]), reverse=True
        )
        for profile in matching:
            for mapping in profile.get("mappings", []):
                if mapping["gesture_name"] == detection.name and self._matches_conditions(
                    mapping.get("conditions", {}), context
                ):
                    self._previous_gesture = detection.name
                    return self.repository.get_action(int(mapping["action_id"]))
        self._previous_gesture = detection.name
        return None

    @staticmethod
    def _matches_profile(profile: dict[str, Any], context: RuleContext) -> bool:
        if not profile.get("enabled"):
            return False
        if profile["name"] == "Global":
            return True
        if profile.get("bundle_id"):
            return bool(profile["bundle_id"] == context.bundle_id)
        return bool(profile.get("application") and profile["application"] == context.application)

    @staticmethod
    def _matches_conditions(conditions: dict[str, Any], context: RuleContext) -> bool:
        allowed = {"app", "bundle_id", "hand", "mode", "previous_gesture", "screen", "hour"}
        if set(conditions) - allowed:
            return False
        comparisons = {
            "app": context.application,
            "bundle_id": context.bundle_id,
            "hand": context.hand,
            "mode": context.mode,
            "previous_gesture": context.previous_gesture,
            "screen": context.screen,
        }
        for key, actual in comparisons.items():
            if key in conditions and conditions[key] != actual:
                return False
        if "hour" in conditions:
            current = (context.now or dt.datetime.now().astimezone()).hour
            hour = conditions["hour"]
            if not isinstance(hour, dict) or set(hour) - {"from", "to"}:
                return False
            start, end = int(hour.get("from", 0)), int(hour.get("to", 24))
            if not 0 <= start <= 23 or not 1 <= end <= 24:
                return False
            if start <= end:
                if not start <= current < end:
                    return False
            elif not (current >= start or current < end):
                return False
        return True
