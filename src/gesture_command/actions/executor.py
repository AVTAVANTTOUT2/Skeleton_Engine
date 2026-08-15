"""Bounded action and macro execution with deadlines and structured results."""

from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess  # nosec B404
import threading
import time
import urllib.request
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Protocol

from gesture_command.actions.models import ActionSpec, ActionType
from gesture_command.actions.security import ActionSecurity
from gesture_command.domain import ActionResult


class ActionRepository(Protocol):
    def get_action(self, action_id: int) -> dict[str, Any] | None: ...

    def get_macro(self, macro_id: int) -> dict[str, Any] | None: ...

    def log_event(self, event: dict[str, Any]) -> int: ...


class PlatformController(Protocol):
    def keypress(self, keys: str) -> None: ...
    def type_text(self, value: str) -> None: ...
    def click(self, button: str = "left", count: int = 1) -> None: ...
    def mouse_down(self, button: str = "left") -> None: ...
    def mouse_up(self, button: str = "left") -> None: ...
    def mouse_position(self) -> tuple[float, float]: ...
    def move_pointer(self, x: float, y: float, *, dragging: bool = False) -> None: ...
    def scroll(self, vertical: float = 0, horizontal: float = 0) -> None: ...
    def run_applescript(self, script: str, timeout: float = 10) -> str: ...
    def run_shortcut(self, name: str) -> None: ...
    def open_application(self, application: str) -> None: ...
    def media(self, command: str, value: float | None = None) -> None: ...
    def window_action(self, name: str) -> None: ...
    def system_action(self, name: str) -> None: ...
    def release_all(self) -> None: ...


class ActionQueueFull(RuntimeError):
    pass


class ActionExecutionError(RuntimeError):
    pass


class ActionExecutor:
    def __init__(
        self,
        repository: ActionRepository,
        platform: PlatformController,
        *,
        workers: int = 4,
        queue_size: int = 32,
        security: ActionSecurity | None = None,
        test_mode: bool = False,
    ):
        if workers < 1 or queue_size < 1:
            raise ValueError("workers and queue_size must be positive")
        self.repository = repository
        self.platform = platform
        self.security = security or ActionSecurity()
        self.test_mode = test_mode
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="gesture-action")
        self._capacity = threading.BoundedSemaphore(workers + queue_size)
        self._closed = False
        self._close_lock = threading.Lock()
        self._cancel = threading.Event()

    def set_test_mode(self, enabled: bool) -> None:
        self.test_mode = enabled

    def submit_action_id(
        self,
        action_id: int,
        *,
        context: dict[str, Any] | None = None,
    ) -> Future[ActionResult]:
        stored = self.repository.get_action(action_id)
        if stored is None:
            raise KeyError(f"action {action_id} not found")
        spec = ActionSpec.model_validate({"type": stored["type"], **stored["config"]})
        self.security.validate_content(spec)
        self.security.ensure_stored_approval(
            spec, dangerous=bool(stored["dangerous"]), approved=bool(stored["approved"])
        )
        action_context = {**(context or {}), "action": stored["name"], "action_id": action_id}
        return self._submit(spec, action_context)

    def submit_safe_test(self, spec: ActionSpec) -> Future[ActionResult]:
        self.security.validate_content(spec)
        self.security.ensure_direct_test_allowed(spec)
        return self._submit(spec, {"action": "API safe test"})

    def _submit(self, spec: ActionSpec, context: dict[str, Any]) -> Future[ActionResult]:
        with self._close_lock:
            if self._closed:
                raise RuntimeError("action executor is closed")
            if not self._capacity.acquire(blocking=False):
                raise ActionQueueFull("action queue is full")
            future = self._pool.submit(self._run, spec, context)
            future.add_done_callback(lambda _: self._capacity.release())
            return future

    def _run(self, spec: ActionSpec, context: dict[str, Any]) -> ActionResult:
        started = time.monotonic()
        try:
            if self.test_mode:
                message = f"test mode: would execute {spec.type.value}"
                result = ActionResult(True, spec.type.value, started, time.monotonic(), message)
            else:
                output = self._execute(spec, deadline=started + spec.timeout, depth=0)
                result = ActionResult(
                    True, spec.type.value, started, time.monotonic(), "completed", output=output
                )
        except Exception as exc:
            result = ActionResult(
                False,
                spec.type.value,
                started,
                time.monotonic(),
                "failed",
                error=f"{type(exc).__name__}: {exc}",
            )
            self.platform.release_all()
        event = {
            "timestamp": time.time(),
            "gesture": context.get("gesture"),
            "hand": context.get("hand"),
            "confidence": context.get("confidence"),
            "application": context.get("application"),
            "action": context.get("action", spec.type.value),
            "success": result.success,
            "error": result.error,
            "latency_ms": result.latency_ms,
            "details": {"type": spec.type.value, "test_mode": self.test_mode},
        }
        with contextlib.suppress(Exception):
            self.repository.log_event(event)
        return result

    def _execute(self, spec: ActionSpec, *, deadline: float, depth: int) -> str | None:
        if self._cancel.is_set():
            raise ActionExecutionError("executor is shutting down")
        if time.monotonic() > deadline:
            raise TimeoutError("action deadline exceeded")
        if depth > 5:
            raise ActionExecutionError("macro nesting exceeds five levels")
        action_type = spec.type
        if action_type == ActionType.KEYPRESS:
            self.platform.keypress(spec.keys or "")
        elif action_type == ActionType.TEXT:
            self.platform.type_text(str(spec.value))
        elif action_type == ActionType.MOUSE_CLICK:
            self.platform.click(spec.button, spec.count)
        elif action_type == ActionType.MOUSE_DOWN:
            self.platform.mouse_down(spec.button)
        elif action_type == ActionType.MOUSE_UP:
            self.platform.mouse_up(spec.button)
        elif action_type == ActionType.MOUSE_MOVE:
            if spec.x is not None and spec.y is not None:
                x, y = spec.x, spec.y
            else:
                current_x, current_y = self.platform.mouse_position()
                x, y = current_x + spec.dx, current_y + spec.dy
            self.platform.move_pointer(x, y)
        elif action_type == ActionType.SCROLL:
            self.platform.scroll(vertical=spec.dy, horizontal=spec.dx)
        elif action_type == ActionType.SHELL:
            return self._shell(
                spec.command or "", min(spec.timeout, max(0.01, deadline - time.monotonic()))
            )
        elif action_type == ActionType.APPLESCRIPT:
            return self.platform.run_applescript(
                spec.script or "", min(spec.timeout, max(0.01, deadline - time.monotonic()))
            )
        elif action_type == ActionType.SHORTCUT:
            self.platform.run_shortcut(spec.name or "")
        elif action_type == ActionType.HTTP:
            self.security.ensure_http_allowed(spec)
            return self._http(spec, min(spec.timeout, max(0.01, deadline - time.monotonic())))
        elif action_type == ActionType.OPEN_APP:
            self.platform.open_application(spec.application or "")
        elif action_type == ActionType.MEDIA:
            value = float(spec.value) if isinstance(spec.value, (int, float)) else None
            self.platform.media(spec.media_command or "", value)
        elif action_type == ActionType.WINDOW:
            self.platform.window_action(spec.window_action or "")
        elif action_type == ActionType.SYSTEM:
            self.platform.system_action(spec.system_action or "")
        elif action_type == ActionType.DELAY:
            self._delay(spec.ms / 1000, deadline)
        elif action_type == ActionType.MACRO:
            self._macro(spec, deadline, depth)
        else:
            raise ActionExecutionError(f"unsupported action type: {action_type}")
        return None

    def _macro(self, spec: ActionSpec, deadline: float, depth: int) -> None:
        steps = spec.steps
        if spec.macro_id is not None:
            stored = self.repository.get_macro(spec.macro_id)
            if stored is None:
                raise ActionExecutionError(f"macro {spec.macro_id} not found")
            deadline = min(deadline, time.monotonic() + stored["timeout_ms"] / 1000)
            steps = [ActionSpec.model_validate(step) for step in stored["steps"]]
        if steps is None:
            raise ActionExecutionError("macro contains no executable steps")
        for step in steps:
            self._execute(step, deadline=deadline, depth=depth + 1)

    def _delay(self, seconds: float, deadline: float) -> None:
        target = min(deadline, time.monotonic() + seconds)
        while time.monotonic() < target:
            if self._cancel.wait(min(0.05, target - time.monotonic())):
                raise ActionExecutionError("macro cancelled")
        if target >= deadline and seconds > 0:
            raise TimeoutError("macro deadline exceeded")

    @staticmethod
    def _shell(command: str, timeout: float) -> str:
        process = subprocess.Popen(  # noqa: S602  # nosec B603
            ["/bin/zsh", "-lc", command],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
        )
        try:
            output, _ = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
            raise TimeoutError(f"shell action exceeded {timeout:.1f}s") from exc
        output = output[-16_384:]
        if process.returncode:
            raise ActionExecutionError(f"shell exited {process.returncode}: {output.strip()}")
        return output.strip()

    @staticmethod
    def _http(spec: ActionSpec, timeout: float) -> str:
        data = None if spec.body is None else json.dumps(spec.body).encode("utf-8")
        headers = {"Content-Type": "application/json", **spec.headers}
        request = urllib.request.Request(  # noqa: S310
            str(spec.url), data=data, headers=headers, method=spec.method
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310  # nosec B310
            if response.length is not None and response.length > 1_000_000:
                raise ActionExecutionError("HTTP action response is too large")
            content: bytes = response.read(1_000_001)
            return content.decode("utf-8", errors="replace")[:1_000_000]

    def close(self, wait: bool = True) -> None:
        with self._close_lock:
            if self._closed:
                return
            self._closed = True
            self._cancel.set()
        self.platform.release_all()
        self._pool.shutdown(wait=wait, cancel_futures=True)
