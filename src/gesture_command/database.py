"""SQLite persistence and schema migrations for local configuration."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import threading
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from gesture_command.config_models import RuntimeSettings

APP_DIR = Path.home() / "Library" / "Application Support" / "SkeletonEngine"
DEFAULT_DB_PATH = APP_DIR / "skeleton-engine.sqlite3"
SCHEMA_VERSION = 1

BUILTIN_GESTURES: tuple[tuple[str, str, str], ...] = (
    ("open_palm", "Open palm", "static"),
    ("fist", "Closed fist", "static"),
    ("thumbs_up", "Thumbs up", "static"),
    ("peace", "Index and middle fingers", "static"),
    ("point", "Index finger", "static"),
    ("pinch", "Thumb and index pinch", "static"),
    ("three_fingers", "Three raised fingers", "static"),
    ("rock", "Index and little fingers", "static"),
    ("swipe_left", "Palm trajectory to the left", "dynamic"),
    ("swipe_right", "Palm trajectory to the right", "dynamic"),
    ("swipe_up", "Palm trajectory upward", "dynamic"),
    ("swipe_down", "Palm trajectory downward", "dynamic"),
    ("circle_clockwise", "Clockwise palm circle", "dynamic"),
    ("circle_counterclockwise", "Counterclockwise palm circle", "dynamic"),
    ("push", "Hand moves toward camera", "dynamic"),
    ("pull", "Hand moves away from camera", "dynamic"),
    ("wrist_rotate", "Wrist rotation", "dynamic"),
    ("move_left_right", "Deliberate left-to-right movement", "dynamic"),
    ("move_right_left", "Deliberate right-to-left movement", "dynamic"),
    ("raise_hand", "Raise the hand", "dynamic"),
    ("lower_hand", "Lower the hand", "dynamic"),
    ("two_hands_spread", "Hands move apart", "two_hand"),
    ("stop", "Two fists held; reserved kill switch", "reserved"),
)

TABLES_FOR_EXPORT = (
    "settings",
    "gestures",
    "gesture_samples",
    "actions",
    "macros",
    "macro_steps",
    "profiles",
    "profile_mappings",
)
TABLE_COLUMNS: dict[str, tuple[str, ...]] = {
    "settings": ("key", "value_json", "updated_at"),
    "gestures": (
        "id",
        "name",
        "description",
        "kind",
        "enabled",
        "confidence_threshold",
        "dwell_ms",
        "cooldown_ms",
        "hysteresis",
        "hand",
        "metadata_json",
    ),
    "gesture_samples": ("id", "gesture_id", "sequence_json", "created_at"),
    "actions": (
        "id",
        "name",
        "type",
        "config_json",
        "dangerous",
        "approved",
        "created_at",
        "updated_at",
    ),
    "macros": ("id", "name", "timeout_ms", "continue_on_error"),
    "macro_steps": ("id", "macro_id", "position", "action_json"),
    "profiles": ("id", "name", "bundle_id", "application", "enabled", "priority"),
    "profile_mappings": (
        "id",
        "profile_id",
        "gesture_name",
        "action_id",
        "conditions_json",
    ),
}
SELECT_SQL = {
    "settings": "SELECT * FROM settings",
    "gestures": "SELECT * FROM gestures",
    "gesture_samples": "SELECT * FROM gesture_samples",
    "actions": "SELECT * FROM actions",
    "macros": "SELECT * FROM macros",
    "macro_steps": "SELECT * FROM macro_steps",
    "profiles": "SELECT * FROM profiles",
    "profile_mappings": "SELECT * FROM profile_mappings",
}
DELETE_SQL = {
    "settings": "DELETE FROM settings",
    "gestures": "DELETE FROM gestures",
    "gesture_samples": "DELETE FROM gesture_samples",
    "actions": "DELETE FROM actions",
    "macros": "DELETE FROM macros",
    "macro_steps": "DELETE FROM macro_steps",
    "profiles": "DELETE FROM profiles",
    "profile_mappings": "DELETE FROM profile_mappings",
}
INSERT_SQL = {
    "settings": "INSERT INTO settings(key,value_json,updated_at) VALUES(?,?,?)",
    "gestures": (
        "INSERT INTO gestures(id,name,description,kind,enabled,confidence_threshold,"
        "dwell_ms,cooldown_ms,hysteresis,hand,metadata_json) VALUES(?,?,?,?,?,?,?,?,?,?,?)"
    ),
    "gesture_samples": (
        "INSERT INTO gesture_samples(id,gesture_id,sequence_json,created_at) VALUES(?,?,?,?)"
    ),
    "actions": (
        "INSERT INTO actions(id,name,type,config_json,dangerous,approved,created_at,updated_at) "
        "VALUES(?,?,?,?,?,?,?,?)"
    ),
    "macros": "INSERT INTO macros(id,name,timeout_ms,continue_on_error) VALUES(?,?,?,?)",
    "macro_steps": "INSERT INTO macro_steps(id,macro_id,position,action_json) VALUES(?,?,?,?)",
    "profiles": (
        "INSERT INTO profiles(id,name,bundle_id,application,enabled,priority) VALUES(?,?,?,?,?,?)"
    ),
    "profile_mappings": (
        "INSERT INTO profile_mappings(id,profile_id,gesture_name,action_id,conditions_json) "
        "VALUES(?,?,?,?,?)"
    ),
}


class DatabaseError(RuntimeError):
    """Raised when the configuration database cannot be used safely."""


class Database:
    def __init__(self, path: str | Path = DEFAULT_DB_PATH):
        self.path = Path(path).expanduser()
        self._local = threading.local()
        self._write_lock = threading.RLock()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=5.0, check_same_thread=False)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA busy_timeout = 5000")
        return connection

    @property
    def connection(self) -> sqlite3.Connection:
        connection = getattr(self._local, "connection", None)
        if connection is None:
            connection = self._connect()
            self._local.connection = connection
        return connection

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            with self.transaction() as connection:
                connection.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS schema_meta (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS settings (
                        key TEXT PRIMARY KEY,
                        value_json TEXT NOT NULL,
                        updated_at REAL NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS gestures (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL UNIQUE,
                        description TEXT NOT NULL DEFAULT '',
                        kind TEXT NOT NULL DEFAULT 'static',
                        enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
                        confidence_threshold REAL NOT NULL DEFAULT 0.75,
                        dwell_ms INTEGER NOT NULL DEFAULT 350,
                        cooldown_ms INTEGER NOT NULL DEFAULT 700,
                        hysteresis REAL NOT NULL DEFAULT 0.08,
                        hand TEXT NOT NULL DEFAULT 'Any',
                        metadata_json TEXT NOT NULL DEFAULT '{}'
                    );
                    CREATE TABLE IF NOT EXISTS gesture_samples (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        gesture_id INTEGER NOT NULL REFERENCES gestures(id) ON DELETE CASCADE,
                        sequence_json TEXT NOT NULL,
                        created_at REAL NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS actions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL UNIQUE,
                        type TEXT NOT NULL,
                        config_json TEXT NOT NULL,
                        dangerous INTEGER NOT NULL DEFAULT 0 CHECK(dangerous IN (0,1)),
                        approved INTEGER NOT NULL DEFAULT 0 CHECK(approved IN (0,1)),
                        created_at REAL NOT NULL,
                        updated_at REAL NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS macros (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL UNIQUE,
                        timeout_ms INTEGER NOT NULL DEFAULT 15000,
                        continue_on_error INTEGER NOT NULL DEFAULT 0
                            CHECK(continue_on_error IN (0,1))
                    );
                    CREATE TABLE IF NOT EXISTS macro_steps (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        macro_id INTEGER NOT NULL REFERENCES macros(id) ON DELETE CASCADE,
                        position INTEGER NOT NULL,
                        action_json TEXT NOT NULL,
                        UNIQUE(macro_id, position)
                    );
                    CREATE TABLE IF NOT EXISTS profiles (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL UNIQUE,
                        bundle_id TEXT UNIQUE,
                        application TEXT,
                        enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
                        priority INTEGER NOT NULL DEFAULT 0
                    );
                    CREATE TABLE IF NOT EXISTS profile_mappings (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
                        gesture_name TEXT NOT NULL,
                        action_id INTEGER NOT NULL REFERENCES actions(id) ON DELETE CASCADE,
                        conditions_json TEXT NOT NULL DEFAULT '{}',
                        UNIQUE(profile_id, gesture_name)
                    );
                    CREATE TABLE IF NOT EXISTS events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        timestamp REAL NOT NULL,
                        gesture TEXT,
                        hand TEXT,
                        confidence REAL,
                        application TEXT,
                        action TEXT,
                        success INTEGER,
                        error TEXT,
                        latency_ms REAL,
                        details_json TEXT NOT NULL DEFAULT '{}'
                    );
                    CREATE INDEX IF NOT EXISTS idx_events_timestamp ON events(timestamp DESC);
                    """
                )
                connection.execute(
                    "INSERT OR REPLACE INTO schema_meta(key, value) VALUES('version', ?)",
                    (str(SCHEMA_VERSION),),
                )
                connection.execute(
                    "INSERT OR IGNORE INTO schema_meta(key, value) VALUES('config_revision', '1')"
                )
                self._seed(connection)
            os.chmod(self.path, 0o600)
        except (OSError, sqlite3.Error) as exc:
            raise DatabaseError(f"cannot initialize database {self.path}: {exc}") from exc

    def _seed(self, connection: sqlite3.Connection) -> None:
        now = time.time()
        settings = RuntimeSettings().model_dump(mode="json")
        connection.execute(
            "INSERT OR IGNORE INTO settings(key, value_json, updated_at) VALUES('runtime', ?, ?)",
            (json.dumps(settings, separators=(",", ":")), now),
        )
        for name, description, kind in BUILTIN_GESTURES:
            enabled = int(kind != "reserved")
            connection.execute(
                """INSERT OR IGNORE INTO gestures
                (name, description, kind, enabled, confidence_threshold, dwell_ms,
                 cooldown_ms, hysteresis, hand, metadata_json)
                VALUES(?, ?, ?, ?, 0.75, 350, 700, 0.08, 'Any', '{}')""",
                (name, description, kind, enabled),
            )
        connection.execute(
            """INSERT OR IGNORE INTO profiles(name, bundle_id, application, enabled, priority)
            VALUES('Global', NULL, NULL, 1, -1000)"""
        )

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._write_lock:
            connection = self.connection
            try:
                connection.execute("BEGIN IMMEDIATE")
                yield connection
                connection.commit()
            except Exception:
                connection.rollback()
                raise

    def close(self) -> None:
        connection = getattr(self._local, "connection", None)
        if connection is not None:
            connection.close()
            self._local.connection = None

    def integrity_check(self) -> str:
        try:
            row = self.connection.execute("PRAGMA integrity_check").fetchone()
        except sqlite3.DatabaseError as exc:
            raise DatabaseError(f"database integrity check failed: {exc}") from exc
        return str(row[0]) if row else "unknown"

    def get_settings(self) -> RuntimeSettings:
        row = self.connection.execute(
            "SELECT value_json FROM settings WHERE key='runtime'"
        ).fetchone()
        if row is None:
            return RuntimeSettings()
        try:
            return RuntimeSettings.model_validate_json(row["value_json"])
        except ValueError as exc:
            raise DatabaseError(f"stored runtime settings are invalid: {exc}") from exc

    def config_revision(self) -> int:
        row = self.connection.execute(
            "SELECT value FROM schema_meta WHERE key='config_revision'"
        ).fetchone()
        return int(row["value"]) if row else 0

    @staticmethod
    def _bump_revision(connection: sqlite3.Connection) -> None:
        connection.execute(
            """INSERT INTO schema_meta(key, value) VALUES('config_revision', '1')
            ON CONFLICT(key) DO UPDATE SET value=CAST(CAST(value AS INTEGER) + 1 AS TEXT)"""
        )

    def update_settings(self, data: Mapping[str, Any]) -> RuntimeSettings:
        current = self.get_settings().model_dump(mode="json")
        merged = _deep_merge(current, dict(data))
        validated = RuntimeSettings.model_validate(merged)
        with self.transaction() as connection:
            connection.execute(
                """INSERT OR REPLACE INTO settings(key, value_json, updated_at)
                VALUES('runtime', ?, ?)""",
                (validated.model_dump_json(), time.time()),
            )
            self._bump_revision(connection)
        return validated

    def list_gestures(self) -> list[dict[str, Any]]:
        rows = self.connection.execute("SELECT * FROM gestures ORDER BY kind, name").fetchall()
        return [_decode_row(row, {"metadata_json": "metadata"}) for row in rows]

    def get_gesture(self, gesture_id: int) -> dict[str, Any] | None:
        row = self.connection.execute("SELECT * FROM gestures WHERE id=?", (gesture_id,)).fetchone()
        return _decode_row(row, {"metadata_json": "metadata"}) if row else None

    def create_gesture(self, data: Mapping[str, Any]) -> dict[str, Any]:
        fields = _validate_gesture(data, partial=False)
        with self.transaction() as connection:
            cursor = connection.execute(
                """INSERT INTO gestures(name, description, kind, enabled, confidence_threshold,
                dwell_ms, cooldown_ms, hysteresis, hand, metadata_json)
                VALUES(:name, :description, :kind, :enabled, :confidence_threshold,
                :dwell_ms, :cooldown_ms, :hysteresis, :hand, :metadata_json)""",
                fields,
            )
            self._bump_revision(connection)
            gesture_id = _last_id(cursor)
        result = self.get_gesture(gesture_id)
        if result is None:
            raise DatabaseError("created gesture could not be read back")
        return result

    def update_gesture(self, gesture_id: int, data: Mapping[str, Any]) -> dict[str, Any] | None:
        fields = _validate_gesture(data, partial=True)
        if not fields:
            return self.get_gesture(gesture_id)
        current = self.get_gesture(gesture_id)
        if current is None:
            return None
        values = {
            "name": current["name"],
            "description": current["description"],
            "kind": current["kind"],
            "enabled": int(current["enabled"]),
            "confidence_threshold": current["confidence_threshold"],
            "dwell_ms": current["dwell_ms"],
            "cooldown_ms": current["cooldown_ms"],
            "hysteresis": current["hysteresis"],
            "hand": current["hand"],
            "metadata_json": json.dumps(current["metadata"], separators=(",", ":")),
        }
        values.update(fields)
        with self.transaction() as connection:
            connection.execute(
                """UPDATE gestures SET name=?, description=?, kind=?, enabled=?,
                   confidence_threshold=?, dwell_ms=?, cooldown_ms=?, hysteresis=?,
                   hand=?, metadata_json=? WHERE id=?""",
                (
                    values["name"],
                    values["description"],
                    values["kind"],
                    values["enabled"],
                    values["confidence_threshold"],
                    values["dwell_ms"],
                    values["cooldown_ms"],
                    values["hysteresis"],
                    values["hand"],
                    values["metadata_json"],
                    gesture_id,
                ),
            )
            self._bump_revision(connection)
        return self.get_gesture(gesture_id)

    def delete_gesture(self, gesture_id: int) -> bool:
        row = self.get_gesture(gesture_id)
        if row and row["kind"] == "reserved":
            raise ValueError("reserved safety gestures cannot be deleted")
        with self.transaction() as connection:
            cursor = connection.execute("DELETE FROM gestures WHERE id=?", (gesture_id,))
            self._bump_revision(connection)
        return cursor.rowcount > 0

    def add_gesture_sample(self, gesture_id: int, sequence: list[Any]) -> int:
        if not 2 <= len(sequence) <= 600:
            raise ValueError("gesture samples require 2 to 600 frames")
        payload = json.dumps(sequence, separators=(",", ":"))
        if len(payload) > 2_000_000:
            raise ValueError("gesture sample is too large")
        with self.transaction() as connection:
            cursor = connection.execute(
                """INSERT INTO gesture_samples(gesture_id, sequence_json, created_at)
                VALUES(?, ?, ?)""",
                (gesture_id, payload, time.time()),
            )
        return _last_id(cursor)

    def list_gesture_samples(self, gesture_id: int) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM gesture_samples WHERE gesture_id=? ORDER BY id", (gesture_id,)
        ).fetchall()
        return [_decode_row(row, {"sequence_json": "sequence"}) for row in rows]

    def list_actions(self) -> list[dict[str, Any]]:
        rows = self.connection.execute("SELECT * FROM actions ORDER BY name").fetchall()
        return [_decode_row(row, {"config_json": "config"}) for row in rows]

    def get_action(self, action_id: int) -> dict[str, Any] | None:
        row = self.connection.execute("SELECT * FROM actions WHERE id=?", (action_id,)).fetchone()
        return _decode_row(row, {"config_json": "config"}) if row else None

    def create_action(
        self,
        name: str,
        action_type: str,
        config: Mapping[str, Any],
        *,
        dangerous: bool,
        approved: bool,
    ) -> dict[str, Any]:
        now = time.time()
        with self.transaction() as connection:
            cursor = connection.execute(
                """INSERT INTO actions(
                    name, type, config_json, dangerous, approved, created_at, updated_at)
                VALUES(?, ?, ?, ?, ?, ?, ?)""",
                (
                    name.strip(),
                    action_type,
                    json.dumps(dict(config), separators=(",", ":")),
                    int(dangerous),
                    int(approved),
                    now,
                    now,
                ),
            )
            self._bump_revision(connection)
            action_id = _last_id(cursor)
        result = self.get_action(action_id)
        if result is None:
            raise DatabaseError("created action could not be read back")
        return result

    def list_macros(self) -> list[dict[str, Any]]:
        rows = self.connection.execute("SELECT * FROM macros ORDER BY name").fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            steps = self.connection.execute(
                "SELECT action_json FROM macro_steps WHERE macro_id=? ORDER BY position",
                (row["id"],),
            ).fetchall()
            item["steps"] = [json.loads(step["action_json"]) for step in steps]
            result.append(item)
        return result

    def create_macro(
        self, name: str, steps: list[Mapping[str, Any]], timeout_ms: int = 15000
    ) -> dict[str, Any]:
        if not 1 <= len(steps) <= 100:
            raise ValueError("a macro requires 1 to 100 steps")
        if not 100 <= timeout_ms <= 120_000:
            raise ValueError("macro timeout must be between 100 and 120000 ms")
        with self.transaction() as connection:
            cursor = connection.execute(
                "INSERT INTO macros(name, timeout_ms) VALUES(?, ?)", (name.strip(), timeout_ms)
            )
            macro_id = _last_id(cursor)
            connection.executemany(
                "INSERT INTO macro_steps(macro_id, position, action_json) VALUES(?, ?, ?)",
                [
                    (macro_id, position, json.dumps(dict(step), separators=(",", ":")))
                    for position, step in enumerate(steps)
                ],
            )
            self._bump_revision(connection)
        return next(item for item in self.list_macros() if item["id"] == macro_id)

    def get_macro(self, macro_id: int) -> dict[str, Any] | None:
        return next((item for item in self.list_macros() if item["id"] == macro_id), None)

    def list_profiles(self) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM profiles ORDER BY priority DESC, name"
        ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            mappings = self.connection.execute(
                """SELECT pm.*, a.name AS action_name FROM profile_mappings pm
                JOIN actions a ON a.id=pm.action_id WHERE pm.profile_id=?
                ORDER BY pm.gesture_name""",
                (row["id"],),
            ).fetchall()
            item["mappings"] = [
                _decode_row(mapping, {"conditions_json": "conditions"}) for mapping in mappings
            ]
            result.append(item)
        return result

    def create_profile(
        self, name: str, bundle_id: str | None, application: str | None, priority: int = 0
    ) -> dict[str, Any]:
        if not name.strip():
            raise ValueError("profile name is required")
        with self.transaction() as connection:
            cursor = connection.execute(
                """INSERT INTO profiles(name, bundle_id, application, priority)
                VALUES(?, ?, ?, ?)""",
                (name.strip(), bundle_id or None, application or None, priority),
            )
            self._bump_revision(connection)
            profile_id = _last_id(cursor)
        return next(item for item in self.list_profiles() if item["id"] == profile_id)

    def upsert_mapping(
        self,
        profile_id: int,
        gesture_name: str,
        action_id: int,
        conditions: Mapping[str, Any] | None = None,
    ) -> None:
        payload = json.dumps(dict(conditions or {}), separators=(",", ":"))
        with self.transaction() as connection:
            connection.execute(
                """INSERT INTO profile_mappings(
                    profile_id, gesture_name, action_id, conditions_json)
                VALUES(?, ?, ?, ?)
                ON CONFLICT(profile_id, gesture_name) DO UPDATE SET
                    action_id=excluded.action_id, conditions_json=excluded.conditions_json""",
                (profile_id, gesture_name, action_id, payload),
            )
            self._bump_revision(connection)

    def resolve_action(
        self, gesture_name: str, bundle_id: str | None, application: str | None
    ) -> dict[str, Any] | None:
        row = self.connection.execute(
            """SELECT a.* FROM profile_mappings pm
            JOIN profiles p ON p.id=pm.profile_id
            JOIN actions a ON a.id=pm.action_id
            WHERE pm.gesture_name=? AND p.enabled=1
              AND (p.name='Global' OR p.bundle_id=? OR (p.bundle_id IS NULL AND p.application=?))
            ORDER BY CASE WHEN p.name='Global' THEN 0 ELSE 1 END DESC, p.priority DESC
            LIMIT 1""",
            (gesture_name, bundle_id, application),
        ).fetchone()
        return _decode_row(row, {"config_json": "config"}) if row else None

    def log_event(self, event: Mapping[str, Any]) -> int:
        with self.transaction() as connection:
            cursor = connection.execute(
                """INSERT INTO events(timestamp, gesture, hand, confidence, application,
                action, success, error, latency_ms, details_json)
                VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    event.get("timestamp", time.time()),
                    event.get("gesture"),
                    event.get("hand"),
                    event.get("confidence"),
                    event.get("application"),
                    event.get("action"),
                    None if event.get("success") is None else int(bool(event.get("success"))),
                    event.get("error"),
                    event.get("latency_ms"),
                    json.dumps(dict(event.get("details") or {}), separators=(",", ":")),
                ),
            )
        return _last_id(cursor)

    def list_events(self, limit: int = 200) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM events ORDER BY timestamp DESC LIMIT ?", (max(1, min(limit, 2000)),)
        ).fetchall()
        return [_decode_row(row, {"details_json": "details"}) for row in rows]

    def export_data(self) -> dict[str, Any]:
        data: dict[str, Any] = {"format": "skeleton-engine", "version": SCHEMA_VERSION}
        for table in TABLES_FOR_EXPORT:
            rows = self.connection.execute(SELECT_SQL[table]).fetchall()
            data[table] = [dict(row) for row in rows]
        return data

    def import_data(self, payload: Mapping[str, Any]) -> None:
        if payload.get("format") != "skeleton-engine" or payload.get("version") != SCHEMA_VERSION:
            raise ValueError("unsupported configuration export")
        allowed = set(TABLES_FOR_EXPORT) | {"format", "version"}
        if set(payload) - allowed:
            raise ValueError("configuration export contains unknown sections")
        settings_rows = payload.get("settings", [])
        for row in settings_rows:
            if row.get("key") == "runtime":
                RuntimeSettings.model_validate_json(row["value_json"])
        with self.transaction() as connection:
            for table in reversed(TABLES_FOR_EXPORT):
                connection.execute(DELETE_SQL[table])
            for table in TABLES_FOR_EXPORT:
                for raw_row in payload.get(table, []):
                    row = dict(raw_row)
                    if not row:
                        continue
                    columns = TABLE_COLUMNS[table]
                    if set(row) != set(columns):
                        raise ValueError(f"invalid columns for {table}")
                    connection.execute(INSERT_SQL[table], tuple(row[name] for name in columns))
            self._seed(connection)
            self._bump_revision(connection)

    def backup(self, destination: str | Path | None = None) -> Path:
        destination_path = (
            Path(destination).expanduser()
            if destination
            else self.path.with_suffix(f".{int(time.time())}.backup.sqlite3")
        )
        destination_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(destination_path) as target:
            self.connection.backup(target)
        os.chmod(destination_path, 0o600)
        return destination_path

    def reset(self) -> Path | None:
        backup = self.backup() if self.path.exists() else None
        self.close()
        for candidate in (self.path, Path(f"{self.path}-wal"), Path(f"{self.path}-shm")):
            if candidate.exists():
                candidate.unlink()
        self.initialize()
        return backup

    def recover_corrupt(self) -> Path:
        self.close()
        corrupt = self.path.with_suffix(f".{int(time.time())}.corrupt.sqlite3")
        shutil.move(self.path, corrupt)
        self.initialize()
        return corrupt


def _decode_row(row: sqlite3.Row, json_fields: Mapping[str, str]) -> dict[str, Any]:
    result = dict(row)
    for source, destination in json_fields.items():
        result[destination] = json.loads(result.pop(source))
    return result


def _last_id(cursor: sqlite3.Cursor) -> int:
    if cursor.lastrowid is None:
        raise DatabaseError("SQLite did not return an inserted row ID")
    return cursor.lastrowid


def _deep_merge(base: dict[str, Any], update: dict[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for key, value in update.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _validate_gesture(data: Mapping[str, Any], *, partial: bool) -> dict[str, Any]:
    defaults: dict[str, Any] = {
        "name": "",
        "description": "",
        "kind": "custom",
        "enabled": True,
        "confidence_threshold": 0.75,
        "dwell_ms": 350,
        "cooldown_ms": 700,
        "hysteresis": 0.08,
        "hand": "Any",
        "metadata": {},
    }
    allowed = set(defaults)
    if set(data) - allowed:
        raise ValueError(f"unknown gesture fields: {sorted(set(data) - allowed)}")
    values = dict(data) if partial else {**defaults, **data}
    if "name" in values:
        name = str(values["name"]).strip().lower().replace(" ", "_")
        if not name or len(name) > 64 or not name.replace("_", "").isalnum():
            raise ValueError("gesture name must be 1-64 letters, digits, or underscores")
        values["name"] = name
    if "kind" in values and values["kind"] not in {
        "static",
        "dynamic",
        "two_hand",
        "custom",
        "reserved",
    }:
        raise ValueError("invalid gesture kind")
    if "hand" in values and values["hand"] not in {"Any", "Left", "Right", "Both"}:
        raise ValueError("invalid hand constraint")
    for field_name, lower, upper in (
        ("confidence_threshold", 0.0, 1.0),
        ("hysteresis", 0.0, 0.5),
        ("dwell_ms", 0, 10000),
        ("cooldown_ms", 0, 60000),
    ):
        if field_name in values and not lower <= values[field_name] <= upper:
            raise ValueError(f"{field_name} must be between {lower} and {upper}")
    if "enabled" in values:
        values["enabled"] = int(bool(values["enabled"]))
    if "metadata" in values:
        values["metadata_json"] = json.dumps(values.pop("metadata"), separators=(",", ":"))
    return values
