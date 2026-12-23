"""Two small helpers for work outside the normal flow of a request.

heavy()      search and reranking use the whole processor. When a class asks at the same moment, twenty searches side by side
             all finish last. Two run at a time, and every step of an earlier question goes before those of a later one.
run_later()  work that goes on after the reply has been sent. Python only keeps a weak link to a running task, so a task nobody
             holds can vanish half-way: this holds it until it is done, and prints its error instead of losing it.
"""
from __future__ import annotations

import asyncio
import heapq
import itertools
import weakref
from contextvars import ContextVar
from typing import Callable, Coroutine

AT_ONCE = 2
arrived: ContextVar[float] = ContextVar("arrived", default=0.0)      # when the question came in; set by the orchestrator
_running: set[asyncio.Task] = set()


class _Line:
    """A semaphore whose queue is ordered by the arrival of the question, not of the step."""

    def __init__(self) -> None:
        self.free, self.waiting, self.count = AT_ONCE, [], itertools.count()

    async def __aenter__(self) -> None:
        if self.free:
            self.free -= 1
            return
        turn = asyncio.get_running_loop().create_future()
        heapq.heappush(self.waiting, (arrived.get(), next(self.count), turn))
        try:
            await turn
        except asyncio.CancelledError:
            if turn.done() and not turn.cancelled():      # it was our turn just as we were cancelled: pass it on
                self._next()
            raise

    async def __aexit__(self, *_) -> None:
        self._next()

    def _next(self) -> None:
        while self.waiting:
            turn = heapq.heappop(self.waiting)[2]
            if not turn.done():
                turn.set_result(None)
                return
        self.free += 1


_lines: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, _Line]" = weakref.WeakKeyDictionary()


async def heavy(work: Callable, *args):
    async with _lines.setdefault(asyncio.get_running_loop(), _Line()):
        return await asyncio.to_thread(work, *args)


def run_later(work: Coroutine, name: str) -> asyncio.Task:
    task = asyncio.create_task(work, name=name)
    _running.add(task)

    def finished(t: asyncio.Task) -> None:
        _running.discard(t)
        if not t.cancelled() and t.exception():
            print(f"background task '{name}' failed: {type(t.exception()).__name__}: {t.exception()}")
    task.add_done_callback(finished)
    return task
