#!/usr/bin/env python3
"""Bring an existing database in line with the recognition fixes.

The code fixes change how gestures are scored, but a database seeded before them
keeps values that were tuned around the defects:

- ``stability_threshold`` 0.018 sat below even a motionless hand, so static poses
  were gated out; the recalibrated default is 0.12.
- ``fist`` was pushed to 0.88 to stop phantom disarms whose real cause was a fist
  and a pinch scoring within the ambiguity margin of one another.
- Static thresholds of 0.75 assumed the confidence the recogniser reported before
  the handedness score stopped being multiplied into it.
- ``pinch`` was mapped to an action while cursor mode already spends it on the
  left click, so every click fired the mapping too.

Idempotent: run it as many times as you like. ``--dry-run`` prints the plan.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from gesture_command.database import DEFAULT_DB_PATH, Database  # noqa: E402
from gesture_command.gestures import POINTER_GESTURES  # noqa: E402

STABILITY_THRESHOLD = 0.12

#: Reachable entry thresholds now that confidence is no longer attenuated.
#: Deliberately conservative: the dwell time and the ambiguity margin, not a high
#: threshold, are what keep false positives out.
GESTURE_THRESHOLDS = {
    "open_palm": 0.75,
    "fist": 0.80,
    "thumbs_up": 0.70,
    "peace": 0.70,
    "point": 0.70,
    "three_fingers": 0.70,
    "rock": 0.70,
    "pinch": 0.75,
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", default=str(DEFAULT_DB_PATH))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    database = Database(Path(args.database))
    database.initialize()
    changes: list[str] = []

    settings = database.get_settings()
    if settings.safety.stability_threshold != STABILITY_THRESHOLD:
        changes.append(
            f"safety.stability_threshold {settings.safety.stability_threshold} "
            f"-> {STABILITY_THRESHOLD}"
        )
        if not args.dry_run:
            database.update_settings({"safety": {"stability_threshold": STABILITY_THRESHOLD}})

    for gesture in database.list_gestures():
        wanted = GESTURE_THRESHOLDS.get(gesture["name"])
        if wanted is None or gesture["confidence_threshold"] == wanted:
            continue
        changes.append(
            f"gesture {gesture['name']}: confidence_threshold "
            f"{gesture['confidence_threshold']} -> {wanted}"
        )
        if not args.dry_run:
            database.update_gesture(int(gesture["id"]), {"confidence_threshold": wanted})

    placeholders = ",".join("?" for _ in POINTER_GESTURES)
    reserved_rows = database.connection.execute(
        f"""SELECT p.name AS profile, m.gesture_name AS gesture, a.name AS action
        FROM profile_mappings m
        JOIN profiles p ON p.id = m.profile_id
        LEFT JOIN actions a ON a.id = m.action_id
        WHERE m.gesture_name IN ({placeholders})""",  # noqa: S608 - fixed-arity placeholders
        tuple(sorted(POINTER_GESTURES)),
    ).fetchall()
    for row in reserved_rows:
        changes.append(
            f"mapping {row['profile']} / {row['gesture']} -> {row['action']}: "
            f"never fires while cursor mode is on ({row['gesture']} is the "
            f"{'click' if row['gesture'] == 'pinch' else 'scroll'})"
        )

    pinch_rows = [row for row in reserved_rows if row["gesture"] == "pinch"]
    if pinch_rows and not args.dry_run:
        with database.transaction() as connection:
            connection.execute("DELETE FROM profile_mappings WHERE gesture_name='pinch'")
            database._bump_revision(connection)  # noqa: SLF001 - no public equivalent
        changes.append(f"removed {len(pinch_rows)} pinch mapping(s); pinch is the left click")

    if not changes:
        print("nothing to repair")
        return 0
    print(("planned:" if args.dry_run else "applied:"))
    for change in changes:
        print(f"  - {change}")
    if not args.dry_run:
        print(f"\nconfig_revision now {database.config_revision()} (engine reloads on its own)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
