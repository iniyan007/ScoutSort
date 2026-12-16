"""Slow steps of a search, run in the background so that leaving the page doesn't cancel them.

A finished step is saved before its job disappears, so the page only ever has to look in two places:
a job that is still running, or else the store.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from threading import Lock

from .models import AgentState
from .store import Store

# Takes a copy of the search and a function to report progress with, and returns the new search.
Step = Callable[[AgentState, Callable[[str], None]], AgentState]


@dataclass
class Job:
    before: AgentState  # shown while the step runs
    label: str
    inline: bool  # the rest of the page stays usable, as when comparing two players
    progress: list[str] = field(default_factory=list)
    future: Future = field(default_factory=Future)


class Jobs:
    def __init__(self, store: Store, engine_name: str):
        self._store, self._engine_name = store, engine_name
        self._pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="scoutsort")
        self._lock, self._jobs = Lock(), {}

    def running(self, search_id: str | None) -> Job | None:
        """Includes a job that failed, until `clear` is called, so the failure can be shown."""
        with self._lock:
            return self._jobs.get(search_id)

    def start(self, search_id: str, before: AgentState, label: str, step: Step, inline: bool = False) -> Job:
        """One job per search. If one is running already, that one is returned and `step` is not run."""
        with self._lock:
            if search_id not in self._jobs:
                job = self._jobs[search_id] = Job(before, label, inline)
                job.future = self._pool.submit(self._run, search_id, job, step)
            return self._jobs[search_id]

    def clear(self, search_id: str, job: Job) -> None:
        with self._lock:
            if self._jobs.get(search_id) is job:
                del self._jobs[search_id]

    def _run(self, search_id: str, job: Job, step: Step) -> None:
        state = step(job.before.model_copy(deep=True), job.progress.append)
        self._store.save_search(search_id, state, self._engine_name)
        self.clear(search_id, job)
