# Actions

Actions are typed, validated records stored in SQLite. Mappings refer to action IDs; an API request cannot submit an arbitrary command for immediate execution.

## Supported types

| Type | Important fields | Example use |
|---|---|---|
| `keypress` | `keys` | `cmd+shift+4` |
| `text` | `value` | Type literal text |
| `mouse_click` | `button`, `count` | Left/right/double/triple click |
| `mouse_down`, `mouse_up` | `button` | Drag or selection |
| `scroll` | `dx`, `dy` | Horizontal/vertical scroll |
| `shell` | `command`, `timeout` | Stored custom script |
| `applescript` | `script`, `timeout` | App automation |
| `shortcut` | `name` | `shortcuts run <name>` |
| `http` | `method`, `url`, `body` | Loopback webhook |
| `open_app` | `application` | Launch by name |
| `media` | `command`, optional `value` | Playback, volume, mute, brightness |
| `window` | `command` | Close/minimize/fullscreen/maximize/tile/move display |
| `system` | `command` | Mission Control, Spaces, app switch, desktop, navigation, zoom |
| `delay` | `ms` | Macro-only pause |
| `macro` | `macro_id` | Run a stored macro |

Media commands: `play_pause`, `next`, `previous`, `volume_up`, `volume_down`, `volume_set`, `mute`, `brightness_up`, `brightness_down`.

Window commands: `close`, `minimize`, `fullscreen`, `maximize`, `left`, `right`, `next_screen`. Window geometry uses the active screen's visible frame and fixed AppleScript; no script comes from the HTTP request.

System commands: `mission_control`, `space_left`, `space_right`, `app_switch`, `show_desktop`, `back`, `forward`, `zoom_in`, `zoom_out`.

## Shell and AppleScript safety

Custom commands are visibly marked dangerous. Creating an action or macro containing one requires the exact confirmation string `APPROVE DANGEROUS ACTION`. Imports containing executable definitions require the same explicit review. The command is then stored, audited, and only executable by ID. Shell uses `/bin/zsh -lc` in an isolated process group with a timeout; timeout cancels the full group. There is no `shell=True`.

HTTP actions accept loopback destinations by default. External destinations require an explicit local setting. Redirects and validation remain subject to the executor timeout.

## Action execution

Execution uses a bounded worker pool and bounded admission semaphore. Vision never waits on shell, HTTP, AppleScript, or a macro. Completion publishes a result and writes a log containing gesture, hand, confidence, app, action, success/error, and latency. Test Mode returns the exact stored action that would run without performing it.
