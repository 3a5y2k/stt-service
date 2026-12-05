import asyncio
from pathlib import Path
import sys
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'service'))
from inference_queue import InferenceQueue


class InferenceQueueTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.queue = InferenceQueue(1)
        self.release = threading.Event()
        self.order = []

    async def asyncTearDown(self):
        self.release.set()
        self.queue.executor.shutdown(wait=True)

    async def block_worker(self):
        loop = asyncio.get_running_loop()
        started = asyncio.Event()

        def work():
            loop.call_soon_threadsafe(started.set)
            if not self.release.wait(5):
                raise TimeoutError('test did not release worker')

        task = asyncio.create_task(self.queue.submit(work, live=False))
        await asyncio.wait_for(started.wait(), 2)
        return task

    async def enqueue(self, name, live=False):
        task = asyncio.create_task(self.queue.submit(lambda: self.order.append(name), live))
        await asyncio.sleep(0)
        return task

    async def test_live_first_fifo_within_priority(self):
        running = await self.block_worker()
        tasks = [await self.enqueue(name, live) for name, live in
                 [('file1', False), ('file2', False), ('live1', True), ('live2', True)]]
        self.assertEqual((self.queue.queued, self.queue.in_flight), (4, 1))
        self.release.set()
        await asyncio.wait_for(asyncio.gather(running, *tasks), 2)
        self.assertEqual(self.order, ['live1', 'live2', 'file1', 'file2'])
        self.assertEqual((self.queue.queued, self.queue.in_flight), (0, 0))

    async def test_cancelled_waiter_removed_running_worker_keeps_slot(self):
        running = await self.block_worker()
        discarded = await self.enqueue('discarded', live=True)
        kept = await self.enqueue('kept')
        for task in (running, discarded):
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertEqual((self.queue.queued, self.queue.in_flight), (1, 1))
        self.release.set()
        await asyncio.wait_for(kept, 2)
        self.assertEqual(self.order, ['kept'])
        self.assertEqual((self.queue.queued, self.queue.in_flight), (0, 0))

    async def test_worker_exception_does_not_block_next_request(self):
        def fail():
            raise ValueError('failed inference')

        with self.assertRaisesRegex(ValueError, 'failed inference'):
            await self.queue.submit(fail, live=True)
        self.assertEqual(await self.queue.submit(lambda: 42, live=False), 42)
