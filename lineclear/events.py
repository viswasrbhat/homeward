"""Live updates for open browser tabs, kept in memory."""

import asyncio
from collections.abc import AsyncIterator


class Shift:
    """Who has the desk open, and what each of them is looking at. A closed tab leaves nothing behind."""

    def __init__(self) -> None:
        self._tabs: dict[str, tuple[str, str]] = {}  # tab -> name, what is open in it

    def look(self, tab: str, name: str, at: str = "") -> None:
        self._tabs[tab] = name, at

    def leave(self, tab: str) -> None:
        self._tabs.pop(tab, None)

    def has(self, tab: str, name: str) -> bool:
        return self._tabs.get(tab, ("", ""))[0] == name

    def people(self) -> list[dict]:
        tabs = list(self._tabs.values())
        return [{"name": name, "at": sorted({at for who, at in tabs if who == name and at})} for name in dict.fromkeys(who for who, _ in tabs)]


class Bus:
    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._listeners: dict[asyncio.Queue, set[str]] = {}

    def attach(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def publish(self, audience: str | set[str], event: str, data: dict) -> None:
        """Safe to call from any thread."""
        if self._loop and not self._loop.is_closed():
            targets = {audience} if isinstance(audience, str) else audience
            self._loop.call_soon_threadsafe(self._deliver, targets, event, data)

    def _deliver(self, targets: set[str], event: str, data: dict) -> None:
        for queue, audiences in list(self._listeners.items()):
            if targets & audiences and not queue.full():
                queue.put_nowait((event, data))

    async def listen(self, audiences: set[str]) -> AsyncIterator[tuple[str, dict] | None]:
        """Yields events, or None every 15 seconds to keep the line open."""
        queue: asyncio.Queue = asyncio.Queue(maxsize=500)
        self._listeners[queue] = audiences
        try:
            while True:
                try:
                    yield await asyncio.wait_for(queue.get(), 15)
                except TimeoutError:
                    yield None
        finally:
            self._listeners.pop(queue, None)
