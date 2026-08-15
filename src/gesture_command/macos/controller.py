"""Native macOS input, application, media, and window controls."""

from __future__ import annotations

import contextlib
import shlex
import subprocess  # nosec B404
import threading
from collections.abc import Sequence
from typing import Any

from gesture_command.macos.screens import ScreenTopology


class PlatformError(RuntimeError):
    pass


class MacOSController:
    """The only production adapter allowed to synthesize local user input."""

    def __init__(self, topology: ScreenTopology | None = None):
        self.topology = topology or ScreenTopology()
        self._lock = threading.RLock()
        self._pressed_mouse: set[str] = set()
        self._pressed_keys: list[Any] = []
        self._keyboard: Any = None
        self._mouse: Any = None

    def _pynput(self) -> tuple[Any, Any]:
        if self._keyboard is None or self._mouse is None:
            try:
                from pynput.keyboard import Controller as KeyboardController
                from pynput.mouse import Controller as MouseController

                self._keyboard = KeyboardController()
                self._mouse = MouseController()
            except Exception as exc:
                raise PlatformError(f"cannot initialize macOS input controllers: {exc}") from exc
        return self._keyboard, self._mouse

    def accessibility_trusted(self, prompt: bool = False) -> bool:
        try:
            import Quartz

            if prompt and hasattr(Quartz, "AXIsProcessTrustedWithOptions"):
                key = getattr(Quartz, "kAXTrustedCheckOptionPrompt", "AXTrustedCheckOptionPrompt")
                return bool(Quartz.AXIsProcessTrustedWithOptions({key: True}))
            return bool(Quartz.AXIsProcessTrusted())
        except Exception:
            return False

    def input_monitoring_trusted(self, prompt: bool = False) -> bool:
        try:
            import Quartz

            function_name = (
                "CGRequestListenEventAccess" if prompt else "CGPreflightListenEventAccess"
            )
            function = getattr(Quartz, function_name, None)
            return bool(function()) if function is not None else True
        except Exception:
            return False

    def keypress(self, keys: str) -> None:
        keyboard, _ = self._pynput()
        parsed = self._parse_keys(keys)
        with self._lock:
            pressed: list[Any] = []
            try:
                for key in parsed[:-1]:
                    keyboard.press(key)
                    pressed.append(key)
                    self._pressed_keys.append(key)
                keyboard.press(parsed[-1])
                keyboard.release(parsed[-1])
            finally:
                for key in reversed(pressed):
                    try:
                        keyboard.release(key)
                    finally:
                        if key in self._pressed_keys:
                            self._pressed_keys.remove(key)

    def type_text(self, value: str) -> None:
        keyboard, _ = self._pynput()
        if len(value) > 10_000:
            raise PlatformError("text action exceeds 10000 characters")
        keyboard.type(value)

    def mouse_position(self) -> tuple[float, float]:
        _, mouse = self._pynput()
        x, y = mouse.position
        return float(x), float(y)

    def move_pointer(self, x: float, y: float, *, dragging: bool = False) -> None:
        try:
            import Quartz

            event_type = Quartz.kCGEventLeftMouseDragged if dragging else Quartz.kCGEventMouseMoved
            event = Quartz.CGEventCreateMouseEvent(
                None, event_type, (float(x), float(y)), Quartz.kCGMouseButtonLeft
            )
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
        except Exception:
            _, mouse = self._pynput()
            mouse.position = (x, y)

    def click(self, button: str = "left", count: int = 1) -> None:
        if button not in {"left", "right", "middle"} or not 1 <= count <= 3:
            raise PlatformError("invalid mouse click")
        _, mouse = self._pynput()
        from pynput.mouse import Button

        mouse.click(getattr(Button, button), count)

    def mouse_down(self, button: str = "left") -> None:
        if button not in {"left", "right", "middle"}:
            raise PlatformError("invalid mouse button")
        _, mouse = self._pynput()
        from pynput.mouse import Button

        with self._lock:
            if button not in self._pressed_mouse:
                mouse.press(getattr(Button, button))
                self._pressed_mouse.add(button)

    def mouse_up(self, button: str = "left") -> None:
        if button not in {"left", "right", "middle"}:
            raise PlatformError("invalid mouse button")
        _, mouse = self._pynput()
        from pynput.mouse import Button

        with self._lock:
            if button in self._pressed_mouse:
                mouse.release(getattr(Button, button))
                self._pressed_mouse.remove(button)

    def scroll(self, vertical: float = 0, horizontal: float = 0) -> None:
        try:
            import Quartz

            event = Quartz.CGEventCreateScrollWheelEvent(
                None,
                Quartz.kCGScrollEventUnitPixel,
                2,
                int(round(vertical)),
                int(round(horizontal)),
            )
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
        except Exception:
            _, mouse = self._pynput()
            mouse.scroll(horizontal / 10.0, vertical / 10.0)

    def media(self, command: str, value: float | None = None) -> None:
        if command == "volume_set":
            level = max(0, min(100, round(float(value or 0) * 100)))
            self.run_applescript(f"set volume output volume {level}")
            return
        if command == "mute":
            self.run_applescript("set volume with output muted")
            return
        key_types = {
            "play_pause": 16,
            "next": 17,
            "previous": 18,
            "volume_up": 0,
            "volume_down": 1,
            "brightness_up": 2,
            "brightness_down": 3,
        }
        if command not in key_types:
            raise PlatformError(f"unknown media command: {command}")
        try:
            import AppKit
            import Quartz

            key_type = key_types[command]
            for state in (0xA, 0xB):
                event_factory = AppKit.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_  # noqa: E501
                event = event_factory(
                    AppKit.NSSystemDefined,
                    (0, 0),
                    0xA00,
                    0,
                    0,
                    0,
                    8,
                    (key_type << 16) | (state << 8),
                    -1,
                )
                Quartz.CGEventPost(Quartz.kCGHIDEventTap, event.CGEvent())
        except Exception as exc:
            raise PlatformError(f"media key failed: {exc}") from exc

    def open_application(self, application: str) -> None:
        if not application or len(application) > 256 or "\x00" in application:
            raise PlatformError("invalid application name")
        result = subprocess.run(  # nosec B603
            ["/usr/bin/open", "-a", application],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if result.returncode:
            raise PlatformError(result.stderr.strip() or f"cannot open {application}")

    def run_shortcut(self, name: str) -> None:
        if not name or len(name) > 256 or "\x00" in name:
            raise PlatformError("invalid shortcut name")
        result = subprocess.run(  # nosec B603
            ["/usr/bin/shortcuts", "run", name],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if result.returncode:
            raise PlatformError(result.stderr.strip() or f"shortcut failed: {name}")

    def run_applescript(self, script: str, timeout: float = 10) -> str:
        if not script or len(script) > 100_000 or "\x00" in script:
            raise PlatformError("invalid AppleScript")
        result = subprocess.run(  # nosec B603
            ["/usr/bin/osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if result.returncode:
            raise PlatformError(result.stderr.strip() or "AppleScript failed")
        return result.stdout.strip()

    def frontmost_application(self) -> tuple[str | None, str | None]:
        try:
            from AppKit import NSWorkspace

            application = NSWorkspace.sharedWorkspace().frontmostApplication()
            if application is None:
                return None, None
            return str(application.localizedName()), str(application.bundleIdentifier())
        except Exception:
            return None, None

    def system_action(self, name: str) -> None:
        key_map = {
            "mission_control": "ctrl+up",
            "space_left": "ctrl+left",
            "space_right": "ctrl+right",
            "app_switch": "cmd+tab",
            "show_desktop": "f11",
            "back": "cmd+[",
            "forward": "cmd+]",
            "zoom_in": "cmd+=",
            "zoom_out": "cmd+-",
        }
        if name in key_map:
            self.keypress(key_map[name])
            return
        if name == "zoom_reset":
            self.keypress("cmd+0")
            return
        raise PlatformError(f"unknown system action: {name}")

    def window_action(self, name: str) -> None:
        fixed_scripts = {
            "close": 'tell application "System Events" to keystroke "w" using command down',
            "minimize": 'tell application "System Events" to keystroke "m" using command down',
            "fullscreen": (
                'tell application "System Events" to keystroke "f" '
                "using {control down, command down}"
            ),
        }
        if name in fixed_scripts:
            self.run_applescript(fixed_scripts[name])
            return
        if name not in {"maximize", "left", "right", "next_screen"}:
            raise PlatformError(f"unknown window action: {name}")
        current_x, current_y = self.mouse_position()
        display = self.topology.display_at(current_x, current_y)
        if name == "next_screen":
            display = self.topology.next_display(display.display_id)
            x, y, width, height = display.x, display.y, display.width, display.height
        elif name == "left":
            x, y, width, height = display.x, display.y, display.width / 2, display.height
        elif name == "right":
            x, y, width, height = (
                display.x + display.width / 2,
                display.y,
                display.width / 2,
                display.height,
            )
        else:
            x, y, width, height = display.x, display.y, display.width, display.height
        bounds = [round(x), round(y), round(x + width), round(y + height)]
        script = (
            'tell application "System Events" to tell first application process '
            "whose frontmost is true "
            f"to set position of front window to {{{bounds[0]}, {bounds[1]}}}\n"
            'tell application "System Events" to tell first application process '
            "whose frontmost is true "
            f"to set size of front window to {{{bounds[2] - bounds[0]}, {bounds[3] - bounds[1]}}}"
        )
        self.run_applescript(script)

    def release_all(self) -> None:
        with self._lock:
            for button in tuple(self._pressed_mouse):
                try:
                    self.mouse_up(button)
                except Exception:
                    self._pressed_mouse.discard(button)
            if self._keyboard is not None:
                for key in reversed(self._pressed_keys):
                    with contextlib.suppress(Exception):
                        self._keyboard.release(key)
                self._pressed_keys.clear()

    @staticmethod
    def _parse_keys(keys: str) -> Sequence[Any]:
        if not keys or len(keys) > 128:
            raise PlatformError("invalid key combination")
        from pynput.keyboard import Key, KeyCode

        aliases = {
            "cmd": Key.cmd,
            "command": Key.cmd,
            "ctrl": Key.ctrl,
            "control": Key.ctrl,
            "alt": Key.alt,
            "option": Key.alt,
            "shift": Key.shift,
            "enter": Key.enter,
            "return": Key.enter,
            "space": Key.space,
            "tab": Key.tab,
            "esc": Key.esc,
            "escape": Key.esc,
            "backspace": Key.backspace,
            "delete": Key.delete,
            "up": Key.up,
            "down": Key.down,
            "left": Key.left,
            "right": Key.right,
            "home": Key.home,
            "end": Key.end,
            "page_up": Key.page_up,
            "page_down": Key.page_down,
        }
        result: list[Any] = []
        # shlex is used only to reject malformed quotes; '+' remains the separator.
        shlex.split(keys)
        for raw in keys.lower().split("+"):
            name = raw.strip()
            if name in aliases:
                result.append(aliases[name])
            elif name.startswith("f") and name[1:].isdigit() and 1 <= int(name[1:]) <= 20:
                result.append(getattr(Key, name))
            elif len(name) == 1:
                result.append(KeyCode.from_char(name))
            else:
                raise PlatformError(f"unsupported key: {name}")
        if not result:
            raise PlatformError("empty key combination")
        return result
