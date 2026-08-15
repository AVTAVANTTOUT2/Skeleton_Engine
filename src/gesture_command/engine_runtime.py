"""Headless camera-to-action engine, independent from API and dashboard."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from concurrent.futures import Future
from typing import Any

import psutil

from gesture_command.actions import ActionExecutor, ActionSecurity
from gesture_command.camera import CameraWorker
from gesture_command.config_models import RuntimeSettings
from gesture_command.database import Database
from gesture_command.domain import (
    ActionResult,
    EngineSnapshot,
    GestureDetection,
    HandObservation,
    SafetyMode,
)
from gesture_command.events import EventBus
from gesture_command.gestures import (
    CompositeRecognizer,
    ContinuousRecognizer,
    DynamicGestureRecognizer,
    GesturePolicy,
    GestureStateMachine,
    RecordedGestureRecognizer,
    SafetyController,
    StaticGestureRecognizer,
)
from gesture_command.gestures.geometry import mean_landmark_motion
from gesture_command.gestures.recording import normalize_sequence
from gesture_command.macos import MacOSController
from gesture_command.mouse import MouseController
from gesture_command.profiles import ProfileRouter
from gesture_command.tracking import MediaPipeHandTracker
from gesture_command.tracking.mediapipe_tracker import draw_landmarks


class GestureEngine:
    def __init__(
        self,
        database: Database,
        *,
        platform: MacOSController | Any | None = None,
        camera: CameraWorker | Any | None = None,
        tracker: MediaPipeHandTracker | Any | None = None,
        event_bus: EventBus | None = None,
    ):
        self.database = database
        self.database.initialize()
        self.settings = database.get_settings()
        self.platform = platform or MacOSController()
        self.camera = camera
        self.tracker = tracker
        self.event_bus = event_bus or EventBus()
        self.snapshot = EngineSnapshot(
            camera_index=self.settings.camera.index,
            test_mode=self.settings.test_mode,
            config_revision=self.database.config_revision(),
        )
        self.static = StaticGestureRecognizer()
        self.dynamic = DynamicGestureRecognizer()
        self.composite = CompositeRecognizer()
        self.recorded = RecordedGestureRecognizer()
        self._continuous: dict[str, ContinuousRecognizer] = defaultdict(ContinuousRecognizer)
        self.states = GestureStateMachine()
        self.safety = self._new_safety(self.settings)
        self.router = ProfileRouter(database)
        self.executor = ActionExecutor(
            database,
            self.platform,
            security=ActionSecurity(self.settings.api.allow_external_http_actions),
            test_mode=self.settings.test_mode,
        )
        self.mouse = MouseController(self.platform, self.settings.mouse, self.platform.topology)
        self._policies = self._load_policies()
        self._running = threading.Event()
        self._stop = threading.Event()
        self._reload = threading.Event()
        self._thread: threading.Thread | None = None
        self._snapshot_lock = threading.RLock()
        self._previous_hands: dict[str, HandObservation] = {}
        self._custom_history: dict[str, deque[HandObservation]] = defaultdict(
            lambda: deque(maxlen=60)
        )
        self._custom_counter = 0
        self._recording_lock = threading.Lock()
        self._recording_gesture_id: int | None = None
        self._recording_frames: list[HandObservation] = []
        self._last_hands_at = 0.0
        self._last_metrics_at = 0.0
        self._last_app_at = 0.0
        self._last_continuous_at = 0.0
        self._app_name: str | None = None
        self._bundle_id: str | None = None
        self._preview_enabled = False
        self._preview_jpeg: bytes | None = None
        self._preview_sequence = 0
        self._preview_lock = threading.Lock()
        self._process = psutil.Process()
        self._hotkey_listener: Any | None = None
        self._load_composites()
        self._load_recorded_samples()

    @property
    def running(self) -> bool:
        return self._running.is_set()

    def start(self, *, background: bool = True) -> None:
        if self.running or (self._thread and self._thread.is_alive()):
            return
        self._stop.clear()
        if background:
            self._thread = threading.Thread(target=self.run, name="gesture-engine", daemon=False)
            self._thread.start()
        else:
            self.run()

    def run(self) -> None:
        self._running.set()
        self._set_snapshot(running=True, last_error=None)
        try:
            self._start_hotkey()
            if self.camera is None:
                self.camera = CameraWorker(self.settings.camera)
            if self.tracker is None:
                self.tracker = MediaPipeHandTracker(self.settings.tracking)
            self.camera.start()
            sequence = -1
            tracking_fps = 0.0
            last_tracking = 0.0
            while not self._stop.is_set():
                if (
                    self._reload.is_set()
                    or self.database.config_revision() != self.snapshot.config_revision
                ):
                    self._apply_reload()
                camera_frame = self.camera.read_latest(sequence, timeout=0.25)
                now = time.monotonic()
                if camera_frame is None:
                    camera_error = getattr(self.camera, "error", None)
                    if camera_error:
                        self._set_snapshot(last_error=f"CameraError: {camera_error}")
                    self._handle_no_hands(now)
                    self._update_metrics(now)
                    continue
                sequence = camera_frame.sequence
                frame = camera_frame.image
                if self.settings.camera.mirror:
                    import cv2

                    frame = cv2.flip(frame, 1)
                tracking_started = time.monotonic()
                hands = self.tracker.process(frame, camera_frame.captured_at)
                tracking_finished = time.monotonic()
                if last_tracking:
                    instantaneous = 1 / max(1e-6, tracking_finished - last_tracking)
                    tracking_fps = (
                        instantaneous
                        if tracking_fps == 0
                        else 0.9 * tracking_fps + 0.1 * instantaneous
                    )
                last_tracking = tracking_finished
                detections = self._recognize(hands)
                self._process_detections(hands, detections, now)
                self._make_preview(frame, hands, detections)
                self._set_snapshot(
                    capture_fps=float(getattr(self.camera, "capture_fps", 0.0)),
                    tracking_fps=tracking_fps,
                    hands_detected=len(hands),
                    gesture_latency_ms=(tracking_finished - tracking_started) * 1000,
                    current_gesture=detections[0].name if detections else None,
                    confidence=detections[0].confidence if detections else 0.0,
                    last_error=None,
                )
                self._update_metrics(now)
        except Exception as exc:
            self._set_snapshot(last_error=f"{type(exc).__name__}: {exc}")
            self.event_bus.publish("engine_error", {"error": self.snapshot.last_error})
        finally:
            self._running.clear()
            self._set_snapshot(running=False)
            self._release_all("engine stopped")
            if self.camera is not None:
                self.camera.stop()
            if self.tracker is not None:
                self.tracker.close()
            if self._hotkey_listener is not None:
                self._hotkey_listener.stop()
                self._hotkey_listener = None
            self.camera = None
            self.tracker = None

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self.camera is not None:
            self.camera.stop()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout)
            if not self._thread.is_alive():
                self._thread = None
        self._release_all("stop requested")

    def close(self) -> None:
        self.stop()
        self.executor.close()
        self.database.close()

    def pause(self, reason: str = "manual") -> None:
        self.safety.pause(reason)
        self._set_snapshot(safety_mode=SafetyMode.PAUSED)
        self._release_all(reason)
        self.event_bus.publish("engine_state", self.status())

    def arm(self, reason: str = "manual") -> None:
        self.safety.arm(reason)
        self._set_snapshot(safety_mode=SafetyMode.ARMED)
        self.event_bus.publish("engine_state", self.status())

    def disarm(self, reason: str = "manual") -> None:
        self.safety.disarm(reason)
        self._set_snapshot(safety_mode=SafetyMode.DISARMED)
        self._release_all(reason)
        self.event_bus.publish("engine_state", self.status())

    def set_test_mode(self, enabled: bool) -> None:
        self.executor.set_test_mode(enabled)
        self.settings.test_mode = enabled
        self._set_snapshot(test_mode=enabled)
        self.event_bus.publish("engine_state", self.status())

    def request_reload(self) -> None:
        self._reload.set()

    def set_preview_enabled(self, enabled: bool) -> None:
        self._preview_enabled = enabled
        if not enabled:
            with self._preview_lock:
                self._preview_jpeg = None

    def preview(self, after_sequence: int = -1) -> tuple[int, bytes | None]:
        with self._preview_lock:
            if self._preview_sequence <= after_sequence:
                return self._preview_sequence, None
            return self._preview_sequence, self._preview_jpeg

    def start_recording(self, gesture_id: int) -> dict[str, Any]:
        gesture = self.database.get_gesture(gesture_id)
        if gesture is None:
            raise KeyError(f"gesture {gesture_id} not found")
        if gesture["kind"] == "reserved":
            raise ValueError("reserved gestures cannot be recorded")
        with self._recording_lock:
            if self._recording_gesture_id is not None:
                raise RuntimeError("another gesture recording is already active")
            self._recording_gesture_id = gesture_id
            self._recording_frames = []
        self.pause("gesture recording")
        return self.recording_status()

    def stop_recording(self) -> dict[str, Any]:
        with self._recording_lock:
            gesture_id = self._recording_gesture_id
            frames = list(self._recording_frames)
            self._recording_gesture_id = None
            self._recording_frames = []
        if gesture_id is None:
            raise RuntimeError("no gesture recording is active")
        normalized = normalize_sequence(frames)
        sample_id = self.database.add_gesture_sample(
            gesture_id, [list(frame) for frame in normalized]
        )
        self._load_recorded_samples()
        return {
            "active": False,
            "gesture_id": gesture_id,
            "sample_id": sample_id,
            "frames": len(frames),
        }

    def cancel_recording(self) -> dict[str, Any]:
        with self._recording_lock:
            gesture_id = self._recording_gesture_id
            self._recording_gesture_id = None
            self._recording_frames = []
        return {"active": False, "gesture_id": gesture_id, "cancelled": True}

    def recording_status(self) -> dict[str, Any]:
        with self._recording_lock:
            return {
                "active": self._recording_gesture_id is not None,
                "gesture_id": self._recording_gesture_id,
                "frames": len(self._recording_frames),
            }

    def status(self) -> dict[str, Any]:
        with self._snapshot_lock:
            return self.snapshot.to_dict()

    def _recognize(self, hands: list[HandObservation]) -> list[GestureDetection]:
        results: list[GestureDetection] = []
        static_by_track: dict[str, GestureDetection] = {}
        continuous_payload: list[dict[str, Any]] = []
        thresholds = {name: policy.confidence_threshold for name, policy in self._policies.items()}
        for hand in hands:
            continuous_payload.append(
                {
                    "track_id": hand.track_id,
                    "hand": hand.handedness.value,
                    "values": self._continuous[hand.track_id].update(hand),
                }
            )
            with self._recording_lock:
                if self._recording_gesture_id is not None and len(self._recording_frames) < 600:
                    self._recording_frames.append(hand)
            previous = self._previous_hands.get(hand.track_id)
            stable = (
                previous is None
                or mean_landmark_motion(previous, hand) <= self.settings.safety.stability_threshold
            )
            static = self.static.recognize(hand, thresholds)
            if static and (stable or static.name == "fist"):
                static_by_track[hand.track_id] = static
                results.append(static)
            dynamic = self.dynamic.update(hand)
            if dynamic:
                results.append(dynamic)
            custom_history = self._custom_history[hand.track_id]
            custom_history.append(hand)
            while custom_history and hand.timestamp - custom_history[0].timestamp > 1.4:
                custom_history.popleft()
            self._custom_counter += 1
            if self._recording_gesture_id is None and self._custom_counter % 3 == 0:
                custom = self.recorded.recognize(tuple(custom_history))
                if custom:
                    results.append(custom)
            self._previous_hands[hand.track_id] = hand
        active_ids = {hand.track_id for hand in hands}
        self._continuous = {
            track_id: recognizer
            for track_id, recognizer in self._continuous.items()
            if track_id in active_ids
        }
        self._previous_hands = {
            track_id: hand
            for track_id, hand in self._previous_hands.items()
            if track_id in active_ids
        }
        self._custom_history = defaultdict(
            lambda: deque(maxlen=60),
            {
                track_id: history
                for track_id, history in self._custom_history.items()
                if track_id in active_ids
            },
        )
        results.extend(self.composite.recognize(hands, static_by_track))
        now = time.monotonic()
        if continuous_payload and now - self._last_continuous_at >= 0.1:
            self.event_bus.publish("continuous", {"hands": continuous_payload})
            self._last_continuous_at = now
        return sorted(results, key=lambda detection: detection.confidence, reverse=True)

    def _process_detections(
        self, hands: list[HandObservation], detections: list[GestureDetection], now: float
    ) -> None:
        if hands:
            self._last_hands_at = now
        else:
            self._handle_no_hands(now)
        transition = self.safety.update(detections, now)
        if transition:
            self._set_snapshot(safety_mode=self.safety.mode)
            if transition in {"paused", "disarmed"}:
                self._release_all(transition)
            self.event_bus.publish("engine_state", self.status())
        if self.safety.actions_allowed and self.settings.mouse.enabled:
            control = next(
                (
                    hand
                    for hand in hands
                    if self.settings.mouse.control_hand == "Any"
                    or hand.handedness.value == self.settings.mouse.control_hand
                ),
                None,
            )
            if control is not None:
                self.mouse.update(control)
            else:
                self.mouse.on_no_hand(now)
        active_ids = {hand.track_id for hand in hands}
        self.states.mark_missing(active_ids, now)
        self._refresh_frontmost_app(now)
        for detection in detections:
            if detection.name in {"stop", self.safety.arm_gesture, self.safety.disarm_gesture}:
                continue
            policy = self._policies.get(detection.name, GesturePolicy())
            routed = self.states.update(detection, policy)
            payload = {
                "gesture": detection.name,
                "hand": str(detection.hand),
                "confidence": detection.confidence,
                "kind": detection.kind,
                "state": routed.state,
                "dwell_progress": routed.dwell_progress,
                "fired": routed.fired,
            }
            self.event_bus.publish("gesture", payload)
            if routed.fired and self.safety.actions_allowed:
                action = self.router.route(
                    detection,
                    application=self._app_name,
                    bundle_id=self._bundle_id,
                    mode=self.safety.mode.value,
                )
                if action:
                    self._submit_action(action, detection)

    def _submit_action(self, action: dict[str, Any], detection: GestureDetection) -> None:
        try:
            future = self.executor.submit_action_id(
                int(action["id"]),
                context={
                    "gesture": detection.name,
                    "hand": str(detection.hand),
                    "confidence": detection.confidence,
                    "application": self._app_name,
                    "action": action["name"],
                },
            )
            action_name = str(action["name"])

            def completed(result_future: Future[ActionResult]) -> None:
                self._action_complete(action_name, result_future)

            future.add_done_callback(completed)
            self._set_snapshot(last_action=action["name"])
        except Exception as exc:
            self._set_snapshot(last_error=f"action rejected: {exc}")

    def _action_complete(self, name: str, future: Future[ActionResult]) -> None:
        try:
            result = future.result()
        except Exception as exc:
            self._set_snapshot(last_error=f"action worker failed: {exc}")
            return
        self._set_snapshot(
            action_latency_ms=result.latency_ms,
            last_action=name,
            last_error=result.error,
        )
        self.event_bus.publish(
            "action",
            {
                "name": name,
                "success": result.success,
                "latency_ms": result.latency_ms,
                "error": result.error,
            },
        )

    def _handle_no_hands(self, now: float) -> None:
        self.mouse.on_no_hand(now)
        if (
            self.safety.actions_allowed
            and self._last_hands_at
            and (now - self._last_hands_at) * 1000 >= self.settings.safety.hand_loss_disarm_ms
        ):
            self.disarm("hand lost")

    def _release_all(self, reason: str) -> None:
        try:
            self.mouse.release(reason)
        finally:
            self.platform.release_all()

    def _refresh_frontmost_app(self, now: float) -> None:
        if now - self._last_app_at < 0.25:
            return
        self._last_app_at = now
        self._app_name, self._bundle_id = self.platform.frontmost_application()
        self._set_snapshot(current_app=self._app_name)

    def _update_metrics(self, now: float) -> None:
        if now - self._last_metrics_at < 1.0:
            return
        self._last_metrics_at = now
        self._set_snapshot(
            cpu_percent=self._process.cpu_percent(None),
            memory_mb=self._process.memory_info().rss / (1024 * 1024),
        )
        self.event_bus.publish("metrics", self.status())

    def _make_preview(
        self,
        frame: Any,
        hands: list[HandObservation],
        detections: list[GestureDetection],
    ) -> None:
        if not self._preview_enabled:
            return
        import cv2

        preview = frame.copy()
        if self.settings.show_landmarks:
            draw_landmarks(preview, hands)
        if detections:
            text = f"{detections[0].name} {detections[0].confidence:.0%}"
            cv2.putText(preview, text, (12, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (70, 220, 160), 2)
        success, encoded = cv2.imencode(".jpg", preview, [cv2.IMWRITE_JPEG_QUALITY, 75])
        if success:
            with self._preview_lock:
                self._preview_sequence += 1
                self._preview_jpeg = bytes(encoded)

    def _apply_reload(self) -> None:
        self._reload.clear()
        updated = self.database.get_settings()
        camera_changed = updated.camera != self.settings.camera
        tracker_changed = updated.tracking != self.settings.tracking
        self.settings = updated
        self._policies = self._load_policies()
        self._load_composites()
        self.router.reload()
        self._load_recorded_samples()
        self.executor.security = ActionSecurity(updated.api.allow_external_http_actions)
        self.executor.set_test_mode(updated.test_mode)
        old_mode = self.safety.mode
        self.safety = self._new_safety(updated)
        self.safety.mode = old_mode
        self.mouse.release("configuration reload")
        self.mouse = MouseController(self.platform, updated.mouse, self.platform.topology)
        self.states.reset()
        self._set_snapshot(
            test_mode=updated.test_mode,
            config_revision=self.database.config_revision(),
            camera_index=updated.camera.index,
        )
        if camera_changed or tracker_changed:
            self._restart_vision(camera_changed, tracker_changed)
        self.event_bus.publish("configuration", {"revision": self.snapshot.config_revision})

    def _restart_vision(self, camera_changed: bool, tracker_changed: bool) -> None:
        if camera_changed and self.camera is not None:
            self.camera.stop()
            self.camera = CameraWorker(self.settings.camera)
            self.camera.start()
        if tracker_changed and self.tracker is not None:
            self.tracker.close()
            self.tracker = MediaPipeHandTracker(self.settings.tracking)

    def _load_policies(self) -> dict[str, GesturePolicy]:
        return {
            row["name"]: GesturePolicy(
                row["confidence_threshold"],
                row["dwell_ms"],
                row["cooldown_ms"],
                row["hysteresis"],
                bool(row["enabled"]),
                row["hand"],
            )
            for row in self.database.list_gestures()
        }

    def _load_composites(self) -> None:
        self.composite.clear_registered()
        for row in self.database.list_gestures():
            expression = row["metadata"].get("expression")
            if row["kind"] != "two_hand" or not expression:
                continue
            try:
                self.composite.register(row["name"], str(expression))
            except ValueError as exc:
                self.event_bus.publish(
                    "configuration_error",
                    {"gesture": row["name"], "error": str(exc)},
                )

    def _load_recorded_samples(self) -> None:
        recognizer = RecordedGestureRecognizer()
        for gesture in self.database.list_gestures():
            if gesture["kind"] != "custom":
                continue
            for sample in self.database.list_gesture_samples(int(gesture["id"]))[:20]:
                recognizer.add_normalized_sample(gesture["name"], sample["sequence"])
        self.recorded = recognizer

    @staticmethod
    def _new_safety(settings: RuntimeSettings) -> SafetyController:
        safety = settings.safety
        return SafetyController(
            start_armed=safety.start_armed,
            arm_gesture=safety.arm_gesture,
            arm_dwell_ms=safety.arm_dwell_ms,
            disarm_gesture=safety.disarm_gesture,
            disarm_dwell_ms=safety.disarm_dwell_ms,
            stop_dwell_ms=safety.stop_dwell_ms,
        )

    def _set_snapshot(self, **changes: Any) -> None:
        with self._snapshot_lock:
            for key, value in changes.items():
                setattr(self.snapshot, key, value)

    def _start_hotkey(self) -> None:
        if not isinstance(self.platform, MacOSController):
            return
        try:
            from pynput.keyboard import GlobalHotKeys, HotKey

            combination = self.settings.safety.global_hotkey.lower()
            canonical = "+".join(
                f"<{part}>" if part in {"cmd", "ctrl", "alt", "shift"} else part
                for part in combination.split("+")
            )
            HotKey.parse(canonical)

            def toggle() -> None:
                if self.safety.actions_allowed:
                    self.pause("global hotkey")
                else:
                    self.arm("global hotkey")

            self._hotkey_listener = GlobalHotKeys({canonical: toggle})
            self._hotkey_listener.start()
        except Exception as exc:
            self._set_snapshot(last_error=f"global hotkey unavailable: {exc}")
