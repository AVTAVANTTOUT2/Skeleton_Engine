# Application profiles and rules

The router reads the frontmost app through `NSWorkspace.shared.frontmostApplication`. A global mapping is the fallback; enabled application profiles override it by priority.

Example behavior:

- `peace` → `Cmd+Tab` in Global.
- `peace` → `Cmd+T` in Safari.
- `peace` → next track in Spotify.
- `peace` → command palette in Visual Studio Code.

Profiles can match the localized app name and/or bundle identifier. Bundle IDs are preferred because display names can change with language. All profile and mapping edits increment the database configuration revision and are hot-reloaded by the engine.

## Conditions

Mappings include an optional `when` object. The first version supports:

- `app` and `bundle_id`;
- `hand` (`Left`, `Right`, or `Any`);
- `mode`;
- `previous_gesture`;
- `screen`;
- `hour` as a start/end range.

Unknown condition keys do not silently match. This makes future rule extensions backward safe. Multiple matching candidates are ordered by profile priority and mapping specificity; global remains the final fallback.

Use the **Profiles** and **Mapping** dashboard sections to create profiles and assign an existing gesture and action. Test Mode is recommended before enabling an app override.
