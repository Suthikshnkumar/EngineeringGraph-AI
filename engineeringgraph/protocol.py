"""PLE protocol v1 transport with cancellation and bounded in-flight work."""
import asyncio
import json
import uuid

class StopTask(Exception):
    pass

class Bridge:
    def __init__(self, ws):
        self.ws=ws
        self.pending={}
        self.cancelled=asyncio.Event()
        self.send_lock=asyncio.Lock()
        self.reader_task=None

    async def send(self, message):
        async with self.send_lock:
            await self.ws.send(json.dumps(message,ensure_ascii=False,allow_nan=False))

    async def read(self):
        try:
            async for raw in self.ws:
                msg=json.loads(raw)
                if msg.get("type")=="cancel":
                    self.cancelled.set()
                    break
                if msg.get("type")=="result":
                    future=self.pending.get(msg.get("id"))
                    if future and not future.done(): future.set_result(msg)
        except Exception:
            pass  # Never log task data or provider error bodies.
        finally:
            self.cancelled.set()

    def start(self):
        self.reader_task=asyncio.create_task(self.read())

    async def interruptible(self, coro, timeout):
        operation=asyncio.ensure_future(coro)
        cancel=asyncio.create_task(self.cancelled.wait())
        try:
            done,_=await asyncio.wait((operation,cancel),timeout=max(.01,timeout),
                                      return_when=asyncio.FIRST_COMPLETED)
            if cancel in done: raise StopTask("cancelled")
            if operation not in done: raise asyncio.TimeoutError()
            return operation.result()
        finally:
            for t in (operation,cancel):
                if not t.done(): t.cancel()
            await asyncio.gather(operation,cancel,return_exceptions=True)

    async def action(self, kind, timeout=120, **payload):
        if self.cancelled.is_set(): raise StopTask("cancelled")
        id=uuid.uuid4().hex
        future=asyncio.get_running_loop().create_future()
        self.pending[id]=future
        try:
            await self.send({"type":kind,"id":id,**payload})
            return await self.interruptible(future,timeout)
        finally:
            self.pending.pop(id,None)

    async def close(self):
        if self.reader_task and not self.reader_task.done():
            self.reader_task.cancel()
            await asyncio.gather(self.reader_task,return_exceptions=True)
