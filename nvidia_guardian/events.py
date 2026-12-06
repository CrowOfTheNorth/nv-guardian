# SPDX-FileCopyrightText: 2026 NV Guardian contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""In-process event bus (carried over from the archived ``shared/event_bus.py``).

Change from the original: subscribing the same handler twice is a no-op, so
starting the controller twice no longer delivers every event twice.
"""

from collections import defaultdict
from collections.abc import Callable
from typing import Any


class LocalEventBus:
    """Simple synchronous pub/sub bus."""

    def __init__(self) -> None:
        self._subscribers: dict[str, list[Callable[[Any], None]]] = defaultdict(list)

    def subscribe(self, topic: str, handler: Callable[[Any], None]) -> None:
        handlers = self._subscribers[topic]
        if handler not in handlers:
            handlers.append(handler)

    def unsubscribe(self, topic: str, handler: Callable[[Any], None]) -> None:
        handlers = self._subscribers.get(topic, [])
        if handler in handlers:
            handlers.remove(handler)

    def publish(self, topic: str, payload: Any) -> None:
        for handler in list(self._subscribers.get(topic, [])):
            handler(payload)


event_bus = LocalEventBus()
