"""Action schemas accepted by persistence, macros, and API."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import ConfigDict, Field, HttpUrl, field_validator, model_validator
from pydantic.main import BaseModel


class ActionType(StrEnum):
    KEYPRESS = "keypress"
    TEXT = "text"
    MOUSE_CLICK = "mouse_click"
    MOUSE_DOWN = "mouse_down"
    MOUSE_UP = "mouse_up"
    MOUSE_MOVE = "mouse_move"
    SCROLL = "scroll"
    SHELL = "shell"
    APPLESCRIPT = "applescript"
    SHORTCUT = "shortcut"
    HTTP = "http"
    OPEN_APP = "open_app"
    MEDIA = "media"
    WINDOW = "window"
    SYSTEM = "system"
    DELAY = "delay"
    MACRO = "macro"


class ActionSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: ActionType
    keys: str | None = None
    value: str | float | int | bool | None = None
    button: str = "left"
    count: int = Field(default=1, ge=1, le=3)
    x: float | None = None
    y: float | None = None
    dx: float = 0
    dy: float = 0
    command: str | None = None
    script: str | None = None
    name: str | None = None
    method: str = "POST"
    url: HttpUrl | None = None
    body: dict[str, Any] | list[Any] | str | int | float | bool | None = None
    headers: dict[str, str] = Field(default_factory=dict)
    application: str | None = None
    media_command: str | None = None
    window_action: str | None = None
    system_action: str | None = None
    timeout: float = Field(default=10.0, gt=0, le=120)
    ms: int = Field(default=0, ge=0, le=120_000)
    macro_id: int | None = Field(default=None, ge=1)
    steps: list[ActionSpec] | None = None

    @field_validator("method")
    @classmethod
    def valid_method(cls, value: str) -> str:
        normalized = value.upper()
        if normalized not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
            raise ValueError("unsupported HTTP method")
        return normalized

    @model_validator(mode="after")
    def required_fields(self) -> ActionSpec:
        required = {
            ActionType.KEYPRESS: ("keys",),
            ActionType.TEXT: ("value",),
            ActionType.SHELL: ("command",),
            ActionType.APPLESCRIPT: ("script",),
            ActionType.SHORTCUT: ("name",),
            ActionType.HTTP: ("url",),
            ActionType.OPEN_APP: ("application",),
            ActionType.MEDIA: ("media_command",),
            ActionType.WINDOW: ("window_action",),
            ActionType.SYSTEM: ("system_action",),
        }
        for field_name in required.get(self.type, ()):
            if getattr(self, field_name) in {None, ""}:
                raise ValueError(f"{field_name} is required for {self.type.value}")
        if self.type == ActionType.MACRO:
            if (self.macro_id is None) == (self.steps is None):
                raise ValueError("macro requires exactly one of macro_id or steps")
            if self.steps is not None and not 1 <= len(self.steps) <= 100:
                raise ValueError("inline macro requires 1 to 100 steps")
        if self.type == ActionType.DELAY and self.ms <= 0:
            raise ValueError("delay requires a positive ms value")
        if self.type in {
            ActionType.MOUSE_CLICK,
            ActionType.MOUSE_DOWN,
            ActionType.MOUSE_UP,
        } and self.button not in {"left", "right", "middle"}:
            raise ValueError("invalid mouse button")
        if self.type == ActionType.MOUSE_MOVE and (self.x is None) != (self.y is None):
            raise ValueError("absolute mouse movement needs both x and y")
        if len(self.headers) > 20 or any(
            len(key) > 100 or len(value) > 1000 for key, value in self.headers.items()
        ):
            raise ValueError("HTTP headers exceed safe limits")
        return self
