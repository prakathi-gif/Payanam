"""Starts, resumes and describes runs. The API and Telegram both use this."""
import sqlite3
import threading
import uuid
from collections.abc import Callable
from datetime import date, datetime, timedelta

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from ..agents.disruption import read_disruption
from ..core.models import HOME_OFFSET, Disruption, Trip
from ..llm.provider import LLM
from ..tracing import flush, observe
from .plan_graph import Planner
from .repair_graph import Repair, note
from .store import Store, app_dir


class NotWaiting(RuntimeError):
    """The run is not paused, so there is nothing to answer."""


class Service:
    def __init__(self, folder=None, make_llm=LLM, clock: Callable[[], datetime] = datetime.now):
        folder = folder or app_dir()
        self.store = Store(folder / "payanam.sqlite3")
        self.make_llm, self.clock = make_llm, clock
        saver = SqliteSaver(sqlite3.connect(folder / "checkpoints.sqlite3", check_same_thread=False))
        self.graphs = {"plan": Planner(self.store, make_llm).build(saver),
                       "repair": Repair(self.store, make_llm).build(saver)}
        self.busy: set[str] = set()
        self.lock = threading.Lock()

    # -- starting -----------------------------------------------------------
    def new_plan(self, text: str, today: date | None = None, wait: bool = True, owner: str | None = None) -> str:
        run_id = uuid.uuid4().hex[:12]
        if owner:
            self.store.set_owner(run_id, owner)
        self.store.add_run(run_id, "plan", run_id)  # the plan's id becomes the trip's id
        self._go(run_id, "plan", {"trip_id": run_id, "text": text, "today": (today or self.clock().date()).isoformat(),
                                  "status": "working"}, wait)
        return run_id

    def new_repair(self, trip_id: str, event: Disruption | str, preview: bool = False, wait: bool = True) -> str:
        trip = self.store.trip(trip_id)
        if trip is None:
            raise KeyError(trip_id)
        log, used = [], self.make_llm()
        if isinstance(event, str):
            event, how = read_disruption(used, trip, event)
            log = [note("disruption", f"Read as {event.kind.replace('_', ' ')} by {how}")]
        elif event.item_id:
            trip.item(event.item_id)  # a KeyError here is better than one mid-run
        # Never offer a ride that has already left. For a past trip, such as an
        # old demo, there is no useful "now", so the agents use their default.
        hit = trip.item(event.item_id) if event.item_id else next(
            (i for i in trip.items if i.type == "activity" and (i.place_id == event.place_id or i.city == event.city)), None)
        happens = hit.starts if event.item_id else event.start - timedelta(minutes=hit.start_offset if hit else HOME_OFFSET)
        if event.known_at is None and self.clock() - timedelta(minutes=HOME_OFFSET) < happens:
            event = event.model_copy(update={"known_at": self.clock()})
        run_id = uuid.uuid4().hex[:12]
        self.store.add_run(run_id, "preview" if preview else "repair", trip_id)
        self._go(run_id, "repair", {
            "trip_id": trip_id, "preview": preview, "before": trip.model_dump(mode="json"), "log": log,
            "event": event.model_dump(mode="json"), "status": "working",
            "llm_calls": used.calls, "llm_tokens": used.tokens}, wait)
        return run_id

    def reply(self, run_id: str, answer: dict, wait: bool = True) -> None:
        view = self.view(run_id)
        if view["busy"] or not view["waiting_for"]:
            raise NotWaiting("This step was already answered.")
        self._go(run_id, view["graph"], Command(resume=answer), wait)

    def resume_unfinished(self) -> list[str]:
        """After a restart, continue runs that stopped in the middle of a step."""
        resumed = []
        for run in self.store.recent_runs():
            snapshot = self._snapshot(run)
            if snapshot.next and not any(t.interrupts for t in snapshot.tasks):
                self._go(run["id"], self._graph(run), None, wait=False)
                resumed.append(run["id"])
        return resumed

    # -- running ------------------------------------------------------------
    @staticmethod
    def _graph(run: dict) -> str:
        return "plan" if run["kind"] == "plan" else "repair"

    def _snapshot(self, run: dict):
        return self.graphs[self._graph(run)].get_state({"configurable": {"thread_id": run["id"]}})

    def _go(self, run_id: str, graph: str, value, wait: bool) -> None:
        with self.lock:
            if run_id in self.busy:
                raise NotWaiting("This run is still working.")
            self.busy.add(run_id)

        def work():
            try:
                with observe(f"{graph}-run", metadata={"run_id": run_id}):
                    self.graphs[graph].invoke(value, {"configurable": {"thread_id": run_id}, "recursion_limit": 100})
            finally:
                self.busy.discard(run_id)
                flush()
        if wait:
            work()
        else:
            threading.Thread(target=work, daemon=True).start()

    def view(self, run_id: str) -> dict:
        run = self.store.run(run_id)
        if run is None:
            raise KeyError(run_id)
        snapshot = self._snapshot(run)
        waiting = [i.value for t in snapshot.tasks for i in t.interrupts]
        busy = run_id in self.busy
        return {"id": run_id, "kind": run["kind"], "graph": self._graph(run), "trip_id": run["trip_id"], "busy": busy,
                "waiting_for": None if busy or not waiting else waiting[0],
                "stopped_midway": bool(snapshot.next) and not waiting and not busy, "state": snapshot.values}
