from fastapi.testclient import TestClient

from gesture_command.actions import LocalTokenStore
from gesture_command.api import create_app
from gesture_command.database import Database
from gesture_command.engine_runtime import GestureEngine
from gesture_command.macos.screens import DisplayInfo, ScreenTopology
from tests.helpers import FakePlatform


class Provider:
    def displays(self):
        return [DisplayInfo(1, "Main", 0, 0, 1000, 800, 2000, 1600, 2, True)]


def api_system(tmp_path):
    database = Database(tmp_path / "db.sqlite3")
    database.initialize()
    platform = FakePlatform(ScreenTopology(provider=Provider()))
    engine = GestureEngine(database, platform=platform)
    token_store = LocalTokenStore(tmp_path / "token")
    app = create_app(engine, database, token_store=token_store, manage_engine=False)
    return database, engine, token_store, TestClient(app)


def test_status_and_authenticated_crud(tmp_path) -> None:
    database, engine, tokens, client = api_system(tmp_path)
    token = tokens.get_or_create()
    headers = {"X-Gesture-Token": token}
    status_response = client.get("/api/status")
    assert status_response.status_code == 200
    assert status_response.json()["product"] == "skeleton-engine"
    assert status_response.json()["api_version"] == 1
    assert client.post("/api/gestures", json={"name": "wave"}).status_code == 401
    gesture = client.post("/api/gestures", json={"name": "wave"}, headers=headers)
    assert gesture.status_code == 201
    action = client.post(
        "/api/actions",
        json={"name": "New tab", "action": {"type": "keypress", "keys": "cmd+t"}},
        headers=headers,
    )
    assert action.status_code == 201
    profile = client.post(
        "/api/profiles",
        json={"name": "Safari", "bundle_id": "com.apple.Safari"},
        headers=headers,
    )
    assert profile.status_code == 201
    mapping = client.post(
        "/api/mappings",
        json={
            "profile_id": profile.json()["id"],
            "gesture_name": "wave",
            "action_id": action.json()["id"],
            "conditions": {},
        },
        headers=headers,
    )
    assert mapping.status_code == 204
    assert any(item["name"] == "Safari" for item in client.get("/api/profiles").json())
    engine.close()


def test_dangerous_creation_requires_exact_confirmation_and_safe_test_is_bounded(tmp_path) -> None:
    _, engine, tokens, client = api_system(tmp_path)
    headers = {"X-Gesture-Token": tokens.get_or_create()}
    payload = {"name": "Script", "action": {"type": "shell", "command": "echo ok"}}
    assert client.post("/api/actions", json=payload, headers=headers).status_code == 422
    payload.update({"approve_dangerous": True, "confirmation": "APPROVE DANGEROUS ACTION"})
    assert client.post("/api/actions", json=payload, headers=headers).status_code == 201
    assert (
        client.post(
            "/api/test/action",
            json={"type": "shell", "command": "echo bypass"},
            headers=headers,
        ).status_code
        == 403
    )
    safe = client.post(
        "/api/test/action",
        json={"type": "keypress", "keys": "cmd+c"},
        headers=headers,
    )
    assert safe.status_code == 200 and safe.json()["success"]
    engine.close()


def test_websocket_requires_token_and_streams_initial_status(tmp_path) -> None:
    _, engine, tokens, client = api_system(tmp_path)
    with client.websocket_connect(f"/api/ws?token={tokens.get_or_create()}") as websocket:
        event = websocket.receive_json()
        assert event["type"] == "status"
        assert event["payload"]["running"] is False
    engine.close()


def test_settings_reject_public_bind_and_config_roundtrip(tmp_path) -> None:
    _, engine, tokens, client = api_system(tmp_path)
    headers = {"X-Gesture-Token": tokens.get_or_create()}
    response = client.patch(
        "/api/settings", json={"data": {"api": {"host": "0.0.0.0"}}}, headers=headers
    )
    assert response.status_code == 422
    exported = client.get("/api/config/export", headers=headers)
    assert exported.status_code == 200
    imported = client.post("/api/config/import", json={"data": exported.json()}, headers=headers)
    assert imported.status_code == 200
    engine.close()


def test_custom_gesture_recording_workflow_is_authenticated(tmp_path) -> None:
    _database, engine, tokens, client = api_system(tmp_path)
    headers = {"X-Gesture-Token": tokens.get_or_create()}
    created = client.post(
        "/api/gestures",
        json={"name": "custom_wave", "kind": "custom"},
        headers=headers,
    )
    assert created.status_code == 201
    gesture = created.json()

    assert (
        client.post("/api/recording/start", json={"gesture_id": gesture["id"]}).status_code == 401
    )
    started = client.post(
        "/api/recording/start",
        json={"gesture_id": gesture["id"]},
        headers=headers,
    )
    assert started.status_code == 200
    assert started.json()["active"] is True
    assert client.get("/api/recording").json()["frames"] == 0
    assert client.post("/api/recording/stop", headers=headers).status_code == 422
    cancelled = client.post("/api/recording/cancel", headers=headers)
    assert cancelled.status_code == 200
    assert cancelled.json()["active"] is False
    engine.close()


def test_two_hand_gesture_expression_is_validated(tmp_path) -> None:
    _database, engine, tokens, client = api_system(tmp_path)
    headers = {"X-Gesture-Token": tokens.get_or_create()}
    invalid = client.post(
        "/api/gestures",
        json={"name": "bad_combo", "kind": "two_hand", "metadata": {}},
        headers=headers,
    )
    assert invalid.status_code == 422
    valid = client.post(
        "/api/gestures",
        json={
            "name": "window_combo",
            "kind": "two_hand",
            "hand": "Both",
            "metadata": {"expression": "left:fist+right:open_palm"},
        },
        headers=headers,
    )
    assert valid.status_code == 201
    engine.close()


def test_dangerous_macro_requires_exact_creation_confirmation(tmp_path) -> None:
    _database, engine, tokens, client = api_system(tmp_path)
    headers = {"X-Gesture-Token": tokens.get_or_create()}
    macro = {
        "name": "Script macro",
        "steps": [{"type": "shell", "command": "/usr/bin/true"}],
        "timeout_ms": 2000,
    }
    assert client.post("/api/macros", json=macro, headers=headers).status_code == 403
    macro.update(
        {
            "approve_dangerous": True,
            "confirmation": "APPROVE DANGEROUS ACTION",
        }
    )
    assert client.post("/api/macros", json=macro, headers=headers).status_code == 201
    engine.close()
