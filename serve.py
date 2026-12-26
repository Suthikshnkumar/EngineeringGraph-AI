"""One PLE protocol-v1 task per connection; no task contents in runtime logs."""
import asyncio
import json
import os
from websockets.asyncio.server import serve
from engineeringgraph.protocol import Bridge
from engineeringgraph.harness import Runner

async def handle(ws):
    b=Bridge(ws)
    runner=None
    try:
        task=json.loads(await asyncio.wait_for(ws.recv(),30))
        if task.get("type")!="task" or task.get("protocol")!=1 or not isinstance(task.get("instruction"),str):
            await b.send({"type":"error","message":"Expected PLE protocol version 1 task"})
            return
        b.start()
        runner=Runner(b,task)
        final=await runner.run()
        await b.send({"type":"done","final_message":final})
    except Exception:
        # Don't echo task content or provider error responses.
        try:
            await b.send({"type":"done","final_message":runner.final() if runner else "Harness initialization failed."})
        except Exception:
            pass
    finally:
        await b.close()

async def main():
    async with serve(handle,"0.0.0.0",int(os.getenv("PORT","8080")),max_size=16*1024*1024,
                     ping_interval=20,ping_timeout=30,compression=None):
        await asyncio.Future()

if __name__=="__main__":
    asyncio.run(main())
