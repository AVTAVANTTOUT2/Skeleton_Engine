import json

import pytest

from gesture_command.database import Database, DatabaseError


def test_schema_crud_profiles_export_import_and_backup(tmp_path) -> None:
    database = Database(tmp_path / "one.sqlite3")
    database.initialize()
    assert database.integrity_check() == "ok"
    before_revision = database.config_revision()
    gesture = database.create_gesture({"name": "wave", "kind": "custom"})
    action = database.create_action(
        "New tab", "keypress", {"keys": "cmd+t"}, dangerous=False, approved=False
    )
    profile = database.create_profile("Safari", "com.apple.Safari", "Safari", 10)
    database.upsert_mapping(profile["id"], gesture["name"], action["id"])
    assert database.config_revision() > before_revision
    assert database.resolve_action("wave", "com.apple.Safari", "Safari")["name"] == "New tab"
    macro = database.create_macro("Launch", [{"type": "keypress", "keys": "cmd+space"}])
    assert macro["steps"][0]["keys"] == "cmd+space"
    sample_id = database.add_gesture_sample(gesture["id"], [[0] * 63, [1] * 63])
    assert sample_id > 0
    payload = database.export_data()
    backup = database.backup(tmp_path / "backup.sqlite3")
    assert backup.exists()
    second = Database(tmp_path / "two.sqlite3")
    second.initialize()
    second.import_data(payload)
    assert any(item["name"] == "wave" for item in second.list_gestures())


def test_invalid_settings_are_rejected_transactionally(tmp_path) -> None:
    database = Database(tmp_path / "db.sqlite3")
    database.initialize()
    original = database.get_settings()
    with pytest.raises(ValueError):
        database.update_settings({"api": {"host": "0.0.0.0"}})
    assert database.get_settings() == original


def test_corrupt_database_has_actionable_error_and_recovery(tmp_path) -> None:
    path = tmp_path / "corrupt.sqlite3"
    path.write_bytes(b"not a sqlite database")
    database = Database(path)
    with pytest.raises(DatabaseError):
        database.initialize()
    recovered = database.recover_corrupt()
    assert recovered.read_bytes() == b"not a sqlite database"
    assert database.integrity_check() == "ok"


def test_import_rejects_invalid_runtime_before_deleting_data(tmp_path) -> None:
    database = Database(tmp_path / "db.sqlite3")
    database.initialize()
    original_count = len(database.list_gestures())
    payload = database.export_data()
    payload["settings"][0]["value_json"] = json.dumps({"api": {"host": "0.0.0.0"}})
    with pytest.raises(ValueError):
        database.import_data(payload)
    assert len(database.list_gestures()) == original_count
