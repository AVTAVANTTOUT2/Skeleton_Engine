"""Operational CLI for engine, data, diagnostics, and service lifecycle."""

from __future__ import annotations

import argparse
import json
import sys
import webbrowser
from pathlib import Path
from typing import Any

from gesture_command.actions import LocalTokenStore, contains_dangerous_definition
from gesture_command.daemon import DaemonController, run_daemon
from gesture_command.database import DEFAULT_DB_PATH, Database
from gesture_command.doctor import run_doctor
from gesture_command.macos.service import (
    install_service,
    restart_service,
    service_status,
    uninstall_service,
)
from gesture_command.tracking import ModelError, ModelManager


def _database(args: argparse.Namespace) -> Database:
    database = Database(args.database)
    database.initialize()
    return database


def _print(data: Any, json_output: bool = False) -> None:
    if json_output or isinstance(data, (dict, list)):
        print(json.dumps(data, indent=2, ensure_ascii=False, default=str))
    else:
        print(data)


def cmd_start(args: argparse.Namespace) -> int:
    _print(DaemonController(args.database).start(), args.json)
    return 0


def cmd_daemon(args: argparse.Namespace) -> int:
    return run_daemon(args.database)


def cmd_stop(args: argparse.Namespace) -> int:
    stopped = DaemonController(args.database).stop()
    _print({"stopped": stopped}, args.json)
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    status_value = DaemonController(args.database).status()
    _print(status_value, args.json)
    return 0 if status_value["running"] else 1


def cmd_list(args: argparse.Namespace) -> int:
    database = _database(args)
    try:
        value = getattr(database, f"list_{args.resource}")()
        _print(value, args.json)
    finally:
        database.close()
    return 0


def cmd_config(args: argparse.Namespace) -> int:
    database = _database(args)
    try:
        if args.operation == "export":
            payload = database.export_data()
            Path(args.path).expanduser().write_text(
                json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            _print({"exported": str(Path(args.path).expanduser())}, args.json)
        elif args.operation == "import":
            payload = json.loads(Path(args.path).expanduser().read_text(encoding="utf-8"))
            if contains_dangerous_definition(payload) and (
                not args.approve_dangerous or args.confirmation != "APPROVE DANGEROUS ACTION"
            ):
                raise ValueError(
                    "import contains executable actions; pass --approve-dangerous "
                    "--confirmation 'APPROVE DANGEROUS ACTION' after review"
                )
            database.import_data(payload)
            _print({"imported": args.path, "revision": database.config_revision()}, args.json)
        elif args.operation == "backup":
            _print({"backup": str(database.backup(args.path))}, args.json)
        elif args.operation == "reset":
            if args.confirm != "RESET":
                raise ValueError("reset requires --confirm RESET")
            _print({"backup": str(database.reset())}, args.json)
        else:
            _print(database.get_settings().model_dump(mode="json"), args.json)
    finally:
        database.close()
    return 0


def cmd_dashboard(args: argparse.Namespace) -> int:
    controller = DaemonController(args.database)
    status_value = controller.status()
    if not status_value["running"]:
        controller.start()
    database = _database(args)
    try:
        settings = database.get_settings()
    finally:
        database.close()
    token = LocalTokenStore().get_or_create()
    target = f"http://{settings.api.host}:{settings.api.port}/?token={token}"
    if args.calibration:
        target += "#calibration"
    webbrowser.open(target)
    _print({"url": f"http://{settings.api.host}:{settings.api.port}/"}, args.json)
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    result = run_doctor(args.database)
    if args.json:
        _print(result, True)
    else:
        for check in result["checks"]:
            print(f"[{check['status'].upper():4}] {check['name']}: {check['details']}")
    return 0 if result["ok"] else 1


def cmd_model_install(args: argparse.Namespace) -> int:
    try:
        path = ModelManager().ensure()
    except ModelError as exc:
        print(f"Model installation failed: {exc}", file=sys.stderr)
        return 1
    _print({"installed": True, "path": str(path)}, args.json)
    return 0


def cmd_service(args: argparse.Namespace) -> int:
    if args.operation == "install":
        _print({"installed": str(install_service(args.database))}, args.json)
    elif args.operation == "uninstall":
        _print({"uninstalled": uninstall_service()}, args.json)
    elif args.operation == "restart":
        restart_service()
        _print({"restarted": True}, args.json)
    else:
        _print(service_status(), args.json)
    return 0


def cmd_menubar(args: argparse.Namespace) -> int:
    from gesture_command.macos.menubar import run_menubar

    database = _database(args)
    run_menubar(database)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="gesture-command", description="Skeleton Engine")
    parser.add_argument("--database", default=str(DEFAULT_DB_PATH))
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    subparsers = parser.add_subparsers(dest="command", required=True)

    for name, handler in (
        ("start", cmd_start),
        ("daemon", cmd_daemon),
        ("stop", cmd_stop),
        ("status", cmd_status),
        ("doctor", cmd_doctor),
        ("model-install", cmd_model_install),
        ("menubar", cmd_menubar),
    ):
        command = subparsers.add_parser(name)
        command.set_defaults(handler=handler)

    for name, resource in (
        ("gestures", "gestures"),
        ("actions", "actions"),
        ("profiles", "profiles"),
        ("macros", "macros"),
    ):
        command = subparsers.add_parser(name)
        command.set_defaults(handler=cmd_list, resource=resource)

    for name, calibration in (("dashboard", False), ("calibrate", True)):
        command = subparsers.add_parser(name)
        command.set_defaults(handler=cmd_dashboard, calibration=calibration)

    config = subparsers.add_parser("config")
    config_subparsers = config.add_subparsers(dest="operation", required=True)
    config_subparsers.add_parser("show").set_defaults(handler=cmd_config)
    export = config_subparsers.add_parser("export")
    export.add_argument("path")
    export.set_defaults(handler=cmd_config)
    import_parser = config_subparsers.add_parser("import")
    import_parser.add_argument("path")
    import_parser.add_argument("--approve-dangerous", action="store_true")
    import_parser.add_argument("--confirmation")
    import_parser.set_defaults(handler=cmd_config)
    backup = config_subparsers.add_parser("backup")
    backup.add_argument("path", nargs="?")
    backup.set_defaults(handler=cmd_config)
    reset = config_subparsers.add_parser("reset")
    reset.add_argument("--confirm")
    reset.set_defaults(handler=cmd_config)

    service_names = {
        "service-install": "install",
        "install-service": "install",
        "service-uninstall": "uninstall",
        "uninstall-service": "uninstall",
        "service-status": "status",
        "service-restart": "restart",
    }
    for name, operation in service_names.items():
        command = subparsers.add_parser(name)
        command.set_defaults(handler=cmd_service, operation=operation)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        if args.json:
            _print({"error": f"{type(exc).__name__}: {exc}"}, True)
        else:
            print(f"error: {exc}", file=sys.stderr)
        return 1
