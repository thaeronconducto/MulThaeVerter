"""One change monitor per API process. Slow clients only need the newest snapshot."""
import asyncio
import json
from . import store


class QueueEvents:
    def __init__(self):
        self.clients = set()
        self.active = asyncio.Event()
        self.latest = None

    async def serve(self):
        previous = None
        while True:
            await self.active.wait()
            stamp = await asyncio.to_thread(store.queue_stamp)
            if stamp != previous or self.latest is None:
                jobs = await asyncio.to_thread(store.jobs)
                self.latest = json.dumps({"jobs": jobs, "worker": stamp[1]}, separators=(",", ":"))
                previous = stamp
                for client in self.clients:
                    if client.full():
                        client.get_nowait()
                    client.put_nowait(self.latest)
            await asyncio.sleep(0.35)

    async def stream(self):
        client = asyncio.Queue(maxsize=1)
        self.clients.add(client)
        self.active.set()
        if self.latest is not None:
            client.put_nowait(self.latest)
        try:
            while True:
                try:
                    data = await asyncio.wait_for(client.get(), 12)
                    yield "data: " + data + "\n\n"
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
        finally:
            self.clients.discard(client)
            if not self.clients:
                self.active.clear()
                self.latest = None
