"""Optional lightweight status menu; the daemon remains independent."""

from __future__ import annotations

import json
import urllib.request
import webbrowser
from typing import Any

from gesture_command.actions import LocalTokenStore
from gesture_command.database import Database


def run_menubar(database: Database) -> None:
    import AppKit
    import objc

    settings = database.get_settings()
    base_url = f"http://{settings.api.host}:{settings.api.port}"
    token = LocalTokenStore().get_or_create()

    class MenuDelegate(AppKit.NSObject):
        status_item: Any

        def applicationDidFinishLaunching_(self, notification: Any) -> None:
            del notification
            self.status_item = AppKit.NSStatusBar.systemStatusBar().statusItemWithLength_(
                AppKit.NSVariableStatusItemLength
            )
            self.status_item.button().setTitle_("🖐")
            menu = AppKit.NSMenu.alloc().init()
            for title, selector in (
                ("Active", "arm:"),
                ("Pause", "pause:"),
                ("Test Mode", "testMode:"),
                ("Open Dashboard", "dashboard:"),
                ("Calibration", "calibration:"),
                ("Quit Skeleton Engine", "quitEngine:"),
            ):
                item = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                    title, selector, ""
                )
                item.setTarget_(self)
                menu.addItem_(item)
            self.status_item.setMenu_(menu)

        @objc.IBAction
        def arm_(self, sender: Any) -> None:
            del sender
            self._post("/api/engine/arm")

        @objc.IBAction
        def pause_(self, sender: Any) -> None:
            del sender
            self._post("/api/engine/pause")

        @objc.IBAction
        def testMode_(self, sender: Any) -> None:
            del sender
            status = self._get("/api/status")
            self._post("/api/engine/test-mode", {"enabled": not status.get("test_mode", False)})

        @objc.IBAction
        def dashboard_(self, sender: Any) -> None:
            del sender
            webbrowser.open(f"{base_url}/?token={token}")

        @objc.IBAction
        def calibration_(self, sender: Any) -> None:
            del sender
            webbrowser.open(f"{base_url}/?token={token}#calibration")

        @objc.IBAction
        def quitEngine_(self, sender: Any) -> None:
            del sender
            self._post("/api/engine/stop")
            AppKit.NSApplication.sharedApplication().terminate_(None)

        def _get(self, path: str) -> dict[str, Any]:
            with urllib.request.urlopen(base_url + path, timeout=2) as response:  # noqa: S310  # nosec B310
                return json.loads(response.read(256_000))

        def _post(self, path: str, body: dict[str, Any] | None = None) -> None:
            request = urllib.request.Request(  # noqa: S310
                base_url + path,
                data=json.dumps(body or {}).encode(),
                headers={"Content-Type": "application/json", "X-Gesture-Token": token},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=3):  # noqa: S310  # nosec B310
                pass

    application = AppKit.NSApplication.sharedApplication()
    delegate = MenuDelegate.alloc().init()
    application.setDelegate_(delegate)
    application.run()
