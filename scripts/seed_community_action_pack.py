#!/usr/bin/env python3
"""Seed a community-inspired local hand-control action pack.

Sources of inspiration (not imported as code — reimplemented with Skeleton Engine
native action types):

- Kuchipudi (Renderix): volume / brightness / media plugin catalog
- VisionControl: desktop switching, Mission Control, app launch, navigation
- HandTrack-MacControl: cursor, click, scroll, window maximize/minimize patterns
- BetterTouchTool common presets: tabs, clipboard, Spaces, Spotlight
- Touchless-MacOS-Control: mute / volume gesture conventions

By default this creates ACTIONS only. Pass --apply-starter-mappings to wire a
small Global starter set. Pass --apply-browser-profiles for Safari/Chrome tab
overrides. Existing actions with the same name are left untouched.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from gesture_command.actions.models import ActionSpec, ActionType  # noqa: E402
from gesture_command.database import DEFAULT_DB_PATH, Database  # noqa: E402

# (display name, ActionSpec kwargs without type handled separately)
ACTION_PACK: list[tuple[str, ActionType, dict[str, Any]]] = [
    # —— Media / sound (Kuchipudi system-control) ——
    ("Media · Volume Up", ActionType.MEDIA, {"media_command": "volume_up"}),
    ("Media · Volume Down", ActionType.MEDIA, {"media_command": "volume_down"}),
    ("Media · Mute Toggle", ActionType.MEDIA, {"media_command": "mute"}),
    ("Media · Play / Pause", ActionType.MEDIA, {"media_command": "play_pause"}),
    ("Media · Next Track", ActionType.MEDIA, {"media_command": "next"}),
    ("Media · Previous Track", ActionType.MEDIA, {"media_command": "previous"}),
    ("Display · Brightness Up", ActionType.MEDIA, {"media_command": "brightness_up"}),
    ("Display · Brightness Down", ActionType.MEDIA, {"media_command": "brightness_down"}),
    # —— Spaces / desktop (VisionControl + BTT) ——
    ("Desktop · Space Left", ActionType.SYSTEM, {"system_action": "space_left"}),
    ("Desktop · Space Right", ActionType.SYSTEM, {"system_action": "space_right"}),
    ("Desktop · Mission Control", ActionType.SYSTEM, {"system_action": "mission_control"}),
    ("Desktop · Show Desktop", ActionType.SYSTEM, {"system_action": "show_desktop"}),
    ("Desktop · App Switcher", ActionType.SYSTEM, {"system_action": "app_switch"}),
    ("Nav · Back", ActionType.SYSTEM, {"system_action": "back"}),
    ("Nav · Forward", ActionType.SYSTEM, {"system_action": "forward"}),
    ("Nav · Zoom In", ActionType.SYSTEM, {"system_action": "zoom_in"}),
    ("Nav · Zoom Out", ActionType.SYSTEM, {"system_action": "zoom_out"}),
    # —— Window management (HandTrack / BTT / Rectangle-like) ——
    ("Window · Close", ActionType.WINDOW, {"window_action": "close"}),
    ("Window · Minimize", ActionType.WINDOW, {"window_action": "minimize"}),
    ("Window · Fullscreen", ActionType.WINDOW, {"window_action": "fullscreen"}),
    ("Window · Maximize", ActionType.WINDOW, {"window_action": "maximize"}),
    ("Window · Tile Left", ActionType.WINDOW, {"window_action": "left"}),
    ("Window · Tile Right", ActionType.WINDOW, {"window_action": "right"}),
    ("Window · Next Display", ActionType.WINDOW, {"window_action": "next_screen"}),
    # —— Pointer discrete extras (continuous cursor is built-in when armed) ——
    ("Pointer · Left Click", ActionType.MOUSE_CLICK, {"button": "left", "count": 1}),
    ("Pointer · Right Click", ActionType.MOUSE_CLICK, {"button": "right", "count": 1}),
    ("Pointer · Double Click", ActionType.MOUSE_CLICK, {"button": "left", "count": 2}),
    ("Pointer · Triple Click", ActionType.MOUSE_CLICK, {"button": "left", "count": 3}),
    ("Pointer · Scroll Up", ActionType.SCROLL, {"dx": 0, "dy": 3}),
    ("Pointer · Scroll Down", ActionType.SCROLL, {"dx": 0, "dy": -3}),
    ("Pointer · Scroll Left", ActionType.SCROLL, {"dx": -3, "dy": 0}),
    ("Pointer · Scroll Right", ActionType.SCROLL, {"dx": 3, "dy": 0}),
    # —— Editing / clipboard (BTT utility presets) ——
    ("Edit · Copy", ActionType.KEYPRESS, {"keys": "cmd+c"}),
    ("Edit · Paste", ActionType.KEYPRESS, {"keys": "cmd+v"}),
    ("Edit · Cut", ActionType.KEYPRESS, {"keys": "cmd+x"}),
    ("Edit · Undo", ActionType.KEYPRESS, {"keys": "cmd+z"}),
    ("Edit · Redo", ActionType.KEYPRESS, {"keys": "cmd+shift+z"}),
    ("Edit · Select All", ActionType.KEYPRESS, {"keys": "cmd+a"}),
    ("Edit · Save", ActionType.KEYPRESS, {"keys": "cmd+s"}),
    ("Edit · Find", ActionType.KEYPRESS, {"keys": "cmd+f"}),
    ("Keys · Escape", ActionType.KEYPRESS, {"keys": "escape"}),
    ("Keys · Enter", ActionType.KEYPRESS, {"keys": "enter"}),
    ("Keys · Delete", ActionType.KEYPRESS, {"keys": "backspace"}),
    ("Keys · Spotlight", ActionType.KEYPRESS, {"keys": "cmd+space"}),
    ("Keys · Lock Screen", ActionType.KEYPRESS, {"keys": "ctrl+cmd+q"}),
    ("Keys · Screenshot Region", ActionType.KEYPRESS, {"keys": "cmd+shift+4"}),
    ("Keys · Screenshot Screen", ActionType.KEYPRESS, {"keys": "cmd+shift+3"}),
    ("Keys · Notification Center", ActionType.KEYPRESS, {"keys": "fn+n"}),
    ("Keys · Control Center", ActionType.KEYPRESS, {"keys": "fn+c"}),
    # —— Browser / tabs ——
    ("Browser · New Tab", ActionType.KEYPRESS, {"keys": "cmd+t"}),
    ("Browser · Close Tab", ActionType.KEYPRESS, {"keys": "cmd+w"}),
    ("Browser · Reopen Tab", ActionType.KEYPRESS, {"keys": "cmd+shift+t"}),
    ("Browser · Next Tab", ActionType.KEYPRESS, {"keys": "ctrl+tab"}),
    ("Browser · Previous Tab", ActionType.KEYPRESS, {"keys": "ctrl+shift+tab"}),
    ("Browser · Refresh", ActionType.KEYPRESS, {"keys": "cmd+r"}),
    ("Browser · Hard Refresh", ActionType.KEYPRESS, {"keys": "cmd+shift+r"}),
    # —— Launch apps ——
    ("App · Safari", ActionType.OPEN_APP, {"application": "Safari"}),
    ("App · Google Chrome", ActionType.OPEN_APP, {"application": "Google Chrome"}),
    ("App · Finder", ActionType.OPEN_APP, {"application": "Finder"}),
    ("App · Terminal", ActionType.OPEN_APP, {"application": "Terminal"}),
    ("App · Music", ActionType.OPEN_APP, {"application": "Music"}),
    ("App · Notes", ActionType.OPEN_APP, {"application": "Notes"}),
    ("App · Messages", ActionType.OPEN_APP, {"application": "Messages"}),
    ("App · Mail", ActionType.OPEN_APP, {"application": "Mail"}),
    ("App · Calendar", ActionType.OPEN_APP, {"application": "Calendar"}),
    ("App · Photos", ActionType.OPEN_APP, {"application": "Photos"}),
    ("App · System Settings", ActionType.OPEN_APP, {"application": "System Settings"}),
    ("App · Visual Studio Code", ActionType.OPEN_APP, {"application": "Visual Studio Code"}),
]

# Small Global starter — avoids open_palm / fist (reserved for arm/disarm/STOP).
STARTER_MAPPINGS: list[tuple[str, str]] = [
    ("swipe_left", "Desktop · Space Left"),
    ("swipe_right", "Desktop · Space Right"),
    ("swipe_up", "Desktop · Mission Control"),
    ("swipe_down", "Desktop · Show Desktop"),
    ("thumbs_up", "Media · Volume Up"),
    ("peace", "Media · Play / Pause"),
    ("three_fingers", "Media · Mute Toggle"),
    ("rock", "Desktop · App Switcher"),
    ("circle_clockwise", "Media · Volume Up"),
    ("circle_counterclockwise", "Media · Volume Down"),
    ("raise_hand", "Display · Brightness Up"),
    ("lower_hand", "Display · Brightness Down"),
    ("push", "Media · Next Track"),
    ("pull", "Media · Previous Track"),
    ("wrist_rotate", "Nav · Zoom In"),
]

BROWSER_MAPPINGS: list[tuple[str, str]] = [
    ("swipe_left", "Browser · Previous Tab"),
    ("swipe_right", "Browser · Next Tab"),
    ("swipe_up", "Nav · Back"),
    ("swipe_down", "Browser · New Tab"),
    ("pinch", "Browser · Close Tab"),
    ("thumbs_up", "Browser · Refresh"),
]


def _spec(action_type: ActionType, fields: dict[str, Any]) -> ActionSpec:
    return ActionSpec(type=action_type, **fields)


def seed(database: Database, *, apply_starter: bool, apply_browsers: bool) -> dict[str, Any]:
    existing = {item["name"]: item for item in database.list_actions()}
    created: list[str] = []
    skipped: list[str] = []
    for name, action_type, fields in ACTION_PACK:
        if name in existing:
            skipped.append(name)
            continue
        spec = _spec(action_type, fields)
        config = spec.model_dump(mode="json", exclude={"type"}, exclude_none=True)
        row = database.create_action(
            name,
            action_type.value,
            config,
            dangerous=False,
            approved=False,
        )
        existing[name] = row
        created.append(name)

    mappings_applied = 0
    profiles_created: list[str] = []
    if apply_starter:
        global_profile = next(p for p in database.list_profiles() if p["name"] == "Global")
        for gesture_name, action_name in STARTER_MAPPINGS:
            action = existing.get(action_name)
            if action is None:
                continue
            database.upsert_mapping(int(global_profile["id"]), gesture_name, int(action["id"]))
            mappings_applied += 1

    if apply_browsers:
        profile_specs = (
            ("Safari", "com.apple.Safari", "Safari"),
            ("Google Chrome", "com.google.Chrome", "Google Chrome"),
        )
        known = {p["name"]: p for p in database.list_profiles()}
        for name, bundle_id, application in profile_specs:
            if name not in known:
                known[name] = database.create_profile(
                    name=name,
                    bundle_id=bundle_id,
                    application=application,
                    priority=100,
                )
                profiles_created.append(name)
            profile = known[name]
            for gesture_name, action_name in BROWSER_MAPPINGS:
                action = existing.get(action_name)
                if action is None:
                    continue
                database.upsert_mapping(int(profile["id"]), gesture_name, int(action["id"]))
                mappings_applied += 1

    return {
        "created_actions": len(created),
        "skipped_actions": len(skipped),
        "total_actions": len(existing),
        "mappings_applied": mappings_applied,
        "profiles_created": profiles_created,
        "created_names": created,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", default=str(DEFAULT_DB_PATH))
    parser.add_argument(
        "--apply-starter-mappings",
        action="store_true",
        help="Wire a conservative Global gesture→action starter set",
    )
    parser.add_argument(
        "--apply-browser-profiles",
        action="store_true",
        help="Add Safari/Chrome profiles that override swipes for tab control",
    )
    args = parser.parse_args()
    database = Database(args.database)
    try:
        database.initialize()
        result = seed(
            database,
            apply_starter=args.apply_starter_mappings,
            apply_browsers=args.apply_browser_profiles,
        )
    finally:
        database.close()
    print(f"created={result['created_actions']} skipped={result['skipped_actions']}")
    print(f"total_actions={result['total_actions']} mappings={result['mappings_applied']}")
    if result["profiles_created"]:
        print("profiles:", ", ".join(result["profiles_created"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
