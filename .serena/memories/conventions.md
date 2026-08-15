# Conventions
- Keep camera capture, tracking, gesture recognition/state, routing/actions, persistence, API, and UI adapters separated.
- Hardware/framework imports are lazy or isolated behind adapters so tests run without camera, Accessibility, AppKit, Quartz, or MediaPipe.
- Dataclasses/Pydantic models define boundary contracts; SQLite repositories own persistence and transactions.
- Use monotonic time for dwell/cooldown/timeouts and epoch UTC timestamps for persisted events.
- Action jobs run on bounded workers/queues; macro delays never block recognition.
- Per-gesture settings include threshold, dwell, cooldown, hysteresis, hand, enabled, and activation constraints.
- Tests use artificial landmarks and fake platform/camera/action adapters; never synthesize real input unintentionally.