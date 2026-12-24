"""The approval step, as a LangGraph graph with no model in it.

    wait for a person -> settle -> tell the customer

Each request is its own thread, saved to disk, so it can wait for days and
survive a restart. It is separate from the chat on purpose: on a shared thread,
the customer's next message silently drops the pause.
"""

import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .db import Store


class Waiting(TypedDict):
    request_id: int
    status: str


class Approvals:
    def __init__(self, store: Store, tell: Callable[[dict], None], path: Path | str):
        self.store = store

        def wait(state: Waiting) -> dict:
            # What comes back is only a wake-up call. The decision itself is read
            # from the database, so nobody can approve by resuming the graph.
            interrupt({"request_id": state["request_id"]})
            return {}

        def settle(state: Waiting) -> dict:
            return {"status": store.settle(state["request_id"])["status"]}

        def notify(state: Waiting) -> dict:
            tell(store.request(state["request_id"]))
            return {}

        graph = StateGraph(Waiting)
        graph.add_node("wait", wait)
        graph.add_node("settle", settle)
        graph.add_node("notify", notify)
        graph.add_edge(START, "wait")
        graph.add_edge("wait", "settle")
        graph.add_conditional_edges("settle", lambda s: "wait" if s["status"] == "pending" else "notify", ["wait", "notify"])
        graph.add_edge("notify", END)
        self._connection = sqlite3.connect(str(path), check_same_thread=False)
        self.graph = graph.compile(checkpointer=SqliteSaver(self._connection))

    def _thread(self, request_id: int) -> dict:
        return {"configurable": {"thread_id": f"{self.store.epoch}:{request_id}"}}

    def start(self, request: dict) -> None:
        self.graph.invoke({"request_id": request["id"], "status": "pending"}, self._thread(request["id"]))

    def resume(self, request_id: int) -> None:
        self.graph.invoke(Command(resume=True), self._thread(request_id))

    def is_waiting(self, request_id: int) -> bool:
        return self.graph.get_state(self._thread(request_id)).next == ("wait",)

    def recover(self) -> int:
        """Finish anything a crash left half done. Runs once at start-up."""
        fixed = 0
        for request in self.store.all("SELECT id, status FROM requests ORDER BY id"):
            state = self.graph.get_state(self._thread(request["id"]))
            if not state.values:
                self.start(request)
                state = self.graph.get_state(self._thread(request["id"]))
                fixed += 1
            if request["status"] == "pending" or not state.next:
                continue
            step = Command(resume=True) if state.next == ("wait",) else None
            self.graph.invoke(step, self._thread(request["id"]))
            fixed += 1
        return fixed

    def close(self) -> None:
        self._connection.close()
