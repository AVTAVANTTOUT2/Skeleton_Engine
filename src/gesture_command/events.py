"""Bounded in-process event fanout for optional clients."""

from __future__ import annotations

import contextlib
import queue
import threading
import time
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class Subscription:
    identifier: int
    queue: queue.Queue[dict[str, Any]]


class EventBus:
    def __init__(self, subscriber_queue_size: int = 128):
        self.subscriber_queue_size = subscriber_queue_size
        self._lock = threading.Lock()
        self._next_identifier = 0
        self._subscribers: dict[int, queue.Queue[dict[str, Any]]] = {}

    def subscribe(self) -> Subscription:
        with self._lock:
            self._next_identifier += 1
            target: queue.Queue[dict[str, Any]] = queue.Queue(self.subscriber_queue_size)
            self._subscribers[self._next_identifier] = target
            return Subscription(self._next_identifier, target)

    def unsubscribe(self, subscription: Subscription) -> None:
        with self._lock:
            self._subscribers.pop(subscription.identifier, None)

    def publish(self, event_type: str, payload: dict[str, Any]) -> None:
        event = {"type": event_type, "timestamp": time.time(), "payload": payload}
        with self._lock:
            subscribers = tuple(self._subscribers.values())
        for target in subscribers:
            try:
                target.put_nowait(event)
            except queue.Full:
                with contextlib.suppress(queue.Empty):
                    target.get_nowait()
                with contextlib.suppress(queue.Full):
                    target.put_nowait(event)
