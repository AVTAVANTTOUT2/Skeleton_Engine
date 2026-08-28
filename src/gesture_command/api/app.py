"""FastAPI app factory; no hardware starts at import time."""

from __future__ import annotations

import asyncio
import queue
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import (
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from gesture_command.actions import (
    ActionSecurity,
    ActionSpec,
    LocalTokenStore,
    contains_dangerous_definition,
)
from gesture_command.camera.devices import camera_authorization_status, list_cameras
from gesture_command.database import Database
from gesture_command.engine_runtime import GestureEngine
from gesture_command.gestures import CompositeRecognizer, pointer_reserved_gestures
from gesture_command.tutorial import tutorial_catalog


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GestureCreate(RequestModel):
    name: str
    description: str = ""
    kind: str = "custom"
    enabled: bool = True
    confidence_threshold: float = Field(default=0.75, ge=0, le=1)
    dwell_ms: int = Field(default=350, ge=0, le=10000)
    cooldown_ms: int = Field(default=700, ge=0, le=60000)
    hysteresis: float = Field(default=0.08, ge=0, le=0.5)
    hand: str = "Any"
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("kind")
    @classmethod
    def creatable_kind(cls, value: str) -> str:
        if value not in {"custom", "two_hand"}:
            raise ValueError("new gestures must be recorded custom or two_hand")
        return value

    @model_validator(mode="after")
    def valid_two_hand_expression(self) -> GestureCreate:
        expression = self.metadata.get("expression")
        if self.kind == "two_hand":
            if not isinstance(expression, str):
                raise ValueError("two_hand gesture requires metadata.expression")
            CompositeRecognizer().register(self.name, expression)
        elif expression is not None:
            raise ValueError("metadata.expression is only valid for two_hand gestures")
        return self


class GesturePatch(RequestModel):
    name: str | None = None
    description: str | None = None
    kind: str | None = None
    enabled: bool | None = None
    confidence_threshold: float | None = Field(default=None, ge=0, le=1)
    dwell_ms: int | None = Field(default=None, ge=0, le=10000)
    cooldown_ms: int | None = Field(default=None, ge=0, le=60000)
    hysteresis: float | None = Field(default=None, ge=0, le=0.5)
    hand: str | None = None
    metadata: dict[str, Any] | None = None


class GestureSampleRequest(RequestModel):
    sequence: list[Any]


class ActionCreate(RequestModel):
    name: str = Field(min_length=1, max_length=128)
    action: ActionSpec
    approve_dangerous: bool = False
    confirmation: str | None = None


class MacroCreate(RequestModel):
    name: str = Field(min_length=1, max_length=128)
    steps: list[ActionSpec] = Field(min_length=1, max_length=100)
    timeout_ms: int = Field(default=15000, ge=100, le=120000)
    approve_dangerous: bool = False
    confirmation: str | None = None


class ProfileCreate(RequestModel):
    name: str = Field(min_length=1, max_length=128)
    bundle_id: str | None = Field(default=None, max_length=256)
    application: str | None = Field(default=None, max_length=256)
    priority: int = Field(default=0, ge=-10000, le=10000)


class MappingCreate(RequestModel):
    profile_id: int = Field(ge=1)
    gesture_name: str = Field(min_length=1, max_length=64)
    action_id: int = Field(ge=1)
    conditions: dict[str, Any] = Field(default_factory=dict)


class TestModeRequest(RequestModel):
    enabled: bool


class PreviewRequest(RequestModel):
    enabled: bool


class CoachingRequest(RequestModel):
    enabled: bool


class SettingsPatch(RequestModel):
    data: dict[str, Any]


class ImportRequest(RequestModel):
    data: dict[str, Any]
    approve_dangerous: bool = False
    confirmation: str | None = None


class RecordingRequest(RequestModel):
    gesture_id: int = Field(ge=1)


def create_app(
    engine: GestureEngine,
    database: Database,
    *,
    token_store: LocalTokenStore | None = None,
    manage_engine: bool = False,
    web_dir: str | Path | None = None,
) -> FastAPI:
    tokens = token_store or LocalTokenStore()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if manage_engine:
            engine.start()
        try:
            yield
        finally:
            if manage_engine:
                await asyncio.to_thread(engine.close)

    app = FastAPI(
        title="Skeleton Engine Local API",
        version="1.0.0",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=["127.0.0.1", "localhost", "[::1]", "testserver"],
    )

    @app.exception_handler(ValueError)
    async def invalid_value(_: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": str(exc)},
        )

    @app.exception_handler(KeyError)
    async def missing_resource(_: Request, exc: KeyError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"detail": str(exc.args[0])},
        )

    @app.exception_handler(RuntimeError)
    async def conflicting_state(_: Request, exc: RuntimeError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"detail": str(exc)},
        )

    def require_token(
        authorization: Annotated[str | None, Header()] = None,
        x_gesture_token: Annotated[str | None, Header()] = None,
    ) -> None:
        if not database.get_settings().api.require_token:
            return
        bearer = None
        if authorization and authorization.lower().startswith("bearer "):
            bearer = authorization[7:].strip()
        if not tokens.verify(x_gesture_token or bearer):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "valid local token required")

    @app.get("/api/status")
    def api_status() -> dict[str, Any]:
        return {
            "product": "skeleton-engine",
            "api_version": 1,
            **engine.status(),
        }

    @app.get("/api/settings")
    def get_settings() -> dict[str, Any]:
        return database.get_settings().model_dump(mode="json")

    @app.patch("/api/settings")
    def patch_settings(payload: SettingsPatch, _: None = Depends(require_token)) -> dict[str, Any]:
        settings = database.update_settings(payload.data)
        engine.request_reload()
        return settings.model_dump(mode="json")

    @app.get("/api/gestures")
    def get_gestures() -> list[dict[str, Any]]:
        return database.list_gestures()

    @app.post("/api/gestures", status_code=status.HTTP_201_CREATED)
    def post_gesture(payload: GestureCreate, _: None = Depends(require_token)) -> dict[str, Any]:
        result = database.create_gesture(payload.model_dump())
        engine.request_reload()
        return result

    @app.patch("/api/gestures/{gesture_id}")
    def patch_gesture(
        gesture_id: int, payload: GesturePatch, _: None = Depends(require_token)
    ) -> dict[str, Any]:
        result = database.update_gesture(gesture_id, payload.model_dump(exclude_none=True))
        if result is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "gesture not found")
        engine.request_reload()
        return result

    @app.delete("/api/gestures/{gesture_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_gesture(gesture_id: int, _: None = Depends(require_token)) -> Response:
        if not database.delete_gesture(gesture_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "gesture not found")
        engine.request_reload()
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.get("/api/gestures/{gesture_id}/samples")
    def get_samples(gesture_id: int) -> list[dict[str, Any]]:
        return database.list_gesture_samples(gesture_id)

    @app.post("/api/gestures/{gesture_id}/samples", status_code=status.HTTP_201_CREATED)
    def post_sample(
        gesture_id: int, payload: GestureSampleRequest, _: None = Depends(require_token)
    ) -> dict[str, int]:
        if database.get_gesture(gesture_id) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "gesture not found")
        return {"id": database.add_gesture_sample(gesture_id, payload.sequence)}

    @app.get("/api/actions")
    def get_actions() -> list[dict[str, Any]]:
        return database.list_actions()

    @app.post("/api/actions", status_code=status.HTTP_201_CREATED)
    def post_action(payload: ActionCreate, _: None = Depends(require_token)) -> dict[str, Any]:
        warnings = ActionSecurity.validate_content(payload.action)
        dangerous = ActionSecurity.is_dangerous(payload.action)
        approved = payload.approve_dangerous and (
            payload.confirmation == "APPROVE DANGEROUS ACTION"
        )
        if dangerous and not approved:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "dangerous actions require approve_dangerous and exact confirmation text",
            )
        action_data = payload.action.model_dump(mode="json", exclude={"type"}, exclude_none=True)
        result = database.create_action(
            payload.name,
            payload.action.type.value,
            action_data,
            dangerous=dangerous,
            approved=approved,
        )
        result["warnings"] = warnings
        engine.request_reload()
        return result

    @app.get("/api/macros")
    def get_macros() -> list[dict[str, Any]]:
        return database.list_macros()

    @app.post("/api/macros", status_code=status.HTTP_201_CREATED)
    def post_macro(payload: MacroCreate, _: None = Depends(require_token)) -> dict[str, Any]:
        for step in payload.steps:
            ActionSecurity.validate_content(step)
        dangerous = any(ActionSecurity.is_dangerous(step) for step in payload.steps)
        if dangerous and (
            not payload.approve_dangerous or payload.confirmation != "APPROVE DANGEROUS ACTION"
        ):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "dangerous macro steps require explicit confirmation",
            )
        result = database.create_macro(
            payload.name,
            [step.model_dump(mode="json", exclude_none=True) for step in payload.steps],
            payload.timeout_ms,
        )
        engine.request_reload()
        return result

    @app.get("/api/profiles")
    def get_profiles() -> list[dict[str, Any]]:
        return database.list_profiles()

    @app.post("/api/profiles", status_code=status.HTTP_201_CREATED)
    def post_profile(payload: ProfileCreate, _: None = Depends(require_token)) -> dict[str, Any]:
        result = database.create_profile(**payload.model_dump())
        engine.request_reload()
        return result

    @app.post("/api/mappings", status_code=status.HTTP_204_NO_CONTENT)
    def post_mapping(payload: MappingCreate, _: None = Depends(require_token)) -> Response:
        database.upsert_mapping(**payload.model_dump())
        engine.request_reload()
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.post("/api/engine/start")
    def start_engine(_: None = Depends(require_token)) -> dict[str, Any]:
        engine.start()
        return engine.status()

    @app.post("/api/engine/stop")
    def stop_engine(_: None = Depends(require_token)) -> dict[str, Any]:
        engine.stop()
        return engine.status()

    @app.post("/api/engine/pause")
    def pause_engine(_: None = Depends(require_token)) -> dict[str, Any]:
        engine.pause("API")
        return engine.status()

    @app.post("/api/engine/arm")
    def arm_engine(_: None = Depends(require_token)) -> dict[str, Any]:
        engine.arm("API")
        return engine.status()

    @app.post("/api/engine/test-mode")
    def test_mode(payload: TestModeRequest, _: None = Depends(require_token)) -> dict[str, Any]:
        engine.set_test_mode(payload.enabled)
        return engine.status()

    @app.post("/api/preview")
    def preview_state(payload: PreviewRequest, _: None = Depends(require_token)) -> dict[str, bool]:
        engine.set_preview_enabled(payload.enabled)
        return {"enabled": payload.enabled}

    @app.post("/api/coaching")
    def coaching_state(
        payload: CoachingRequest, _: None = Depends(require_token)
    ) -> dict[str, bool]:
        engine.set_coaching_enabled(payload.enabled)
        return {"enabled": payload.enabled}

    @app.get("/api/tutorial/logs")
    def tutorial_logs(limit: int = Query(default=200, ge=1, le=500)) -> dict[str, Any]:
        """Where each gesture stopped, newest first. Populated while coaching is on."""
        return {"entries": engine.logs(limit)}

    @app.get("/api/tutorial")
    def tutorial() -> dict[str, Any]:
        settings = database.get_settings()
        reserved = pointer_reserved_gestures(settings.mouse)
        mappings = {
            mapping["gesture_name"]: mapping["action_name"]
            for profile in database.list_profiles()
            for mapping in profile.get("mappings", [])
        }
        return {
            "cursor_mode": settings.mouse.enabled,
            "control_hand": settings.mouse.control_hand,
            "arm_gesture": settings.safety.arm_gesture,
            "disarm_gesture": settings.safety.disarm_gesture,
            "reserved": sorted(reserved),
            "gestures": tutorial_catalog(database.list_gestures(), mappings, reserved),
        }

    @app.get("/api/recording")
    def recording_status() -> dict[str, Any]:
        return engine.recording_status()

    @app.post("/api/recording/start")
    def recording_start(
        payload: RecordingRequest, _: None = Depends(require_token)
    ) -> dict[str, Any]:
        return engine.start_recording(payload.gesture_id)

    @app.post("/api/recording/stop")
    def recording_stop(_: None = Depends(require_token)) -> dict[str, Any]:
        return engine.stop_recording()

    @app.post("/api/recording/cancel")
    def recording_cancel(_: None = Depends(require_token)) -> dict[str, Any]:
        return engine.cancel_recording()

    @app.get("/api/cameras")
    def cameras() -> dict[str, Any]:
        return {
            "authorization": camera_authorization_status(),
            "devices": [device.to_dict() for device in list_cameras()],
        }

    @app.post("/api/test/action")
    async def test_action(payload: ActionSpec, _: None = Depends(require_token)) -> dict[str, Any]:
        try:
            result = await asyncio.wrap_future(engine.executor.submit_safe_test(payload))
        except PermissionError as exc:
            raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
        return {
            "success": result.success,
            "message": result.message,
            "error": result.error,
            "latency_ms": result.latency_ms,
        }

    @app.get("/api/logs")
    def logs(limit: int = Query(default=200, ge=1, le=2000)) -> list[dict[str, Any]]:
        return database.list_events(limit)

    @app.get("/api/config/export")
    def export_config(_: None = Depends(require_token)) -> dict[str, Any]:
        return database.export_data()

    @app.post("/api/config/import")
    def import_config(payload: ImportRequest, _: None = Depends(require_token)) -> dict[str, int]:
        if contains_dangerous_definition(payload.data) and (
            not payload.approve_dangerous or payload.confirmation != "APPROVE DANGEROUS ACTION"
        ):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "configuration contains executable actions; explicit confirmation required",
            )
        database.import_data(payload.data)
        engine.request_reload()
        return {"revision": database.config_revision()}

    @app.post("/api/config/backup")
    def backup_config(_: None = Depends(require_token)) -> dict[str, str]:
        return {"path": str(database.backup())}

    @app.post("/api/config/reset")
    def reset_config(_: None = Depends(require_token)) -> dict[str, Any]:
        backup = database.reset()
        engine.request_reload()
        return {"backup": str(backup) if backup else None}

    async def valid_websocket_token(websocket: WebSocket) -> bool:
        if not database.get_settings().api.require_token:
            return True
        candidate = websocket.query_params.get("token")
        return tokens.verify(candidate)

    @app.websocket("/api/ws")
    async def websocket_events(websocket: WebSocket) -> None:
        if not await valid_websocket_token(websocket):
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="token required")
            return
        await websocket.accept()
        subscription = engine.event_bus.subscribe()
        try:
            await websocket.send_json({"type": "status", "payload": engine.status()})
            while True:
                try:
                    event = await asyncio.to_thread(subscription.queue.get, True, 1.0)
                    await websocket.send_json(event)
                except queue.Empty:
                    await websocket.send_json({"type": "heartbeat", "timestamp": time.time()})
        except WebSocketDisconnect:
            pass
        finally:
            engine.event_bus.unsubscribe(subscription)

    @app.get("/api/preview.mjpeg")
    async def preview_stream(token: str | None = None) -> StreamingResponse:
        if database.get_settings().api.require_token and not tokens.verify(token):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "valid local token required")
        engine.set_preview_enabled(True)

        async def frames() -> AsyncIterator[bytes]:
            sequence = -1
            interval = 1 / database.get_settings().api.preview_fps
            try:
                while True:
                    sequence, jpeg = engine.preview(sequence)
                    if jpeg:
                        yield (
                            b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                            + str(len(jpeg)).encode("ascii")
                            + b"\r\n\r\n"
                            + jpeg
                            + b"\r\n"
                        )
                    await asyncio.sleep(interval)
            finally:
                engine.set_preview_enabled(False)

        return StreamingResponse(frames(), media_type="multipart/x-mixed-replace; boundary=frame")

    static_root = Path(web_dir) if web_dir else Path(__file__).resolve().parent.parent / "web"
    if static_root.exists():
        assets = static_root / "assets"
        if assets.exists():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")

        @app.get("/", include_in_schema=False)
        def dashboard() -> FileResponse:
            return FileResponse(static_root / "index.html")

        @app.get("/{path:path}", include_in_schema=False)
        def dashboard_fallback(path: str, request: Request) -> FileResponse:
            del request
            if path.startswith("api/"):
                raise HTTPException(status.HTTP_404_NOT_FOUND)
            candidate = (static_root / path).resolve()
            if candidate.is_relative_to(static_root.resolve()) and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(static_root / "index.html")

    return app
