# Local API

The FastAPI application defaults to `http://127.0.0.1:8765`. OpenAPI is available at `/docs` and `/openapi.json` while the daemon is running. The dashboard uses WebSocket events instead of one-second polling.

## Authentication

Read-only status/catalog endpoints are local and unauthenticated. Mutations require either:

```text
X-Gesture-Token: <token>
```

or `Authorization: Bearer <token>`. The token is generated locally at `~/Library/Application Support/SkeletonEngine/api-token` with mode `0600`. WebSocket and MJPEG clients pass `?token=<token>`.

## Resources

- `GET /api/status`, `GET/PATCH /api/settings`
- `GET/POST /api/gestures`, `PATCH/DELETE /api/gestures/{id}`
- `GET/POST /api/gestures/{id}/samples`
- `GET/POST /api/actions`
- `GET/POST /api/macros`
- `GET/POST /api/profiles`, `POST /api/mappings`
- `POST /api/engine/start|stop|pause|arm|test-mode`
- `GET /api/cameras`, `POST /api/preview`, `GET /api/preview.mjpeg`
- `GET /api/recording`, `POST /api/recording/start|stop|cancel`
- `POST /api/test/action` (stored action ID only)
- `GET /api/logs`
- `GET /api/config/export`, `POST /api/config/import|backup|reset`
- `WS /api/ws`

Pydantic rejects unknown fields on request models. Invalid data returns 422, missing records 404, conflicts 409, and missing authentication 401. Mutating configuration increments a revision observed by the engine for hot reload.

## WebSocket events

After connection, the client receives the current status. Subsequent envelopes contain `type`, Unix `timestamp`, and `payload`. Event types include engine state, gesture detections, continuous values, action results, logs, app changes, camera state, and metrics. Each subscriber has a bounded queue; the oldest event is dropped if a slow client falls behind.

## Video preview

Video is disabled by default. `POST /api/preview` enables JPEG generation and `/api/preview.mjpeg` exposes the local stream. Turning it off stops JPEG encoding, not the tracking camera. Never reverse-proxy this endpoint without adding transport authentication.

## Bind policy

Runtime settings validate the API host as loopback (`127.0.0.1`, `::1`, or `localhost`). `0.0.0.0` is rejected. External HTTP actions are also disabled by default and are independent from API binding.
