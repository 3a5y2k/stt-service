"""Shared inference queue for the pinned upstream simple serving mode."""

import asyncio
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from typing import Any, Callable

logger = logging.getLogger(__name__)


def _env_int(name: str, default: int) -> int:
    value = (os.getenv(name) or '').strip()
    try:
        return int(value) if value else default
    except ValueError:
        logger.warning('%s=%r is not an integer; using %s', name, value, default)
        return default


MAX_QUEUE_SIZE = _env_int('MAX_QUEUE_SIZE', 32)
GPU_CONCURRENCY = _env_int('GPU_CONCURRENCY', 1)


class InferenceQueue:
    """FIFO within each priority; only the event loop mutates queue state."""

    def __init__(self, concurrency):
        self.concurrency = concurrency
        self.executor = ThreadPoolExecutor(max_workers=concurrency)
        self.live = {}
        self.normal = {}
        self.in_flight = 0

    @property
    def queued(self):
        return len(self.live) + len(self.normal)

    async def submit(self, call, live):
        loop = asyncio.get_running_loop()
        result = loop.create_future()
        waiting = self.live if live else self.normal
        waiting[result] = call
        self._dispatch(loop)
        try:
            return await result
        finally:
            waiting.pop(result, None)

    def _dispatch(self, loop):
        while self.in_flight < self.concurrency and (self.live or self.normal):
            waiting = self.live or self.normal
            result = next(iter(waiting))
            call = waiting.pop(result)
            if result.cancelled():
                continue
            try:
                worker = loop.run_in_executor(self.executor, call)
            except Exception as exc:
                result.set_exception(exc)
                continue
            self.in_flight += 1
            worker.add_done_callback(partial(self._finished, loop, result))

    def _finished(self, loop, result, worker):
        # A cancelled caller does not cancel its worker or release its slot.
        self.in_flight -= 1
        try:
            value = worker.result()
        except asyncio.CancelledError:
            result.cancel()
        except BaseException as exc:
            if not result.done():
                result.set_exception(exc)
        else:
            if not result.done():
                result.set_result(value)
        loop.call_soon(self._dispatch, loop)


_queue = InferenceQueue(GPU_CONCURRENCY)


async def run_in_queue(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    return await _queue.submit(partial(fn, *args, **kwargs), live=False)


async def run_live_in_queue(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    return await _queue.submit(partial(fn, *args, **kwargs), live=True)


def get_queue_metrics() -> dict:
    return {
        'requests_queued': _queue.queued,
        'requests_in_flight': _queue.in_flight,
        'gpu_concurrency': GPU_CONCURRENCY,
        'max_queue_size': MAX_QUEUE_SIZE,
    }
