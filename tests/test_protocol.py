import asyncio
import base64
import json
import unittest
from unittest.mock import patch
from websockets.asyncio.server import serve
from websockets.asyncio.client import connect
from serve import handle
from engineeringgraph.mcp import MCP

def call(id,name,args):
    return {"role":"assistant","content":"","tool_calls":[{"id":id,"type":"function",
             "function":{"name":name,"arguments":json.dumps(args)}}]}

class FakeModel:
    name="mock-model"
    def __init__(self): self.pos=0
    async def complete(self,*args):
        options=[call("a","write_text",{"path":"/app/hello.txt","text":"hello"}),
                 call("b","check_artifact",{"path":"/app/hello.txt"}),
                 call("c","finish",{"summary":"Wrote /app/hello.txt"})]
        msg=options[self.pos];self.pos+=1
        return msg,{"input_tokens":5,"output_tokens":3,"cache_read_tokens":0}
    async def close(self): pass

class SlowModel(FakeModel):
    async def complete(self,*args): await asyncio.sleep(100)

TASK={"type":"task","protocol":1,"session":"test","instruction":"Write hello to /app/hello.txt.",
      "workdir":"/app","limits":{"agent_timeout_sec":60,"exec_timeout_sec":10},"mcp_servers":[]}

class ProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def test_end_to_end(self):
        with patch("engineeringgraph.harness.Model",FakeModel):
            async with serve(handle,"127.0.0.1",0) as server:
                port=server.sockets[0].getsockname()[1]
                async with connect(f"ws://127.0.0.1:{port}") as ws:
                    await ws.send(json.dumps(TASK)); usage=0; wrote=False
                    while True:
                        msg=json.loads(await asyncio.wait_for(ws.recv(),5))
                        if msg["type"]=="usage": usage+=1
                        elif msg["type"]=="write_file":
                            self.assertEqual(msg["path"],"/app/hello.txt")
                            self.assertEqual(base64.b64decode(msg["content_b64"]),b"hello")
                            wrote=True
                            await ws.send(json.dumps({"type":"result","id":msg["id"],"ok":True,"size":5}))
                        elif msg["type"]=="exec":
                            await ws.send(json.dumps({"type":"result","id":msg["id"],"exit_code":0,
                                "output":json.dumps({"path":"/app/hello.txt","size":5,"exists":True,"container_ok":None})}))
                        elif msg["type"]=="done":
                            self.assertIn("/app/hello.txt",msg["final_message"]);break
                        else: self.fail(f"Unexpected protocol type {msg['type']}")
                    self.assertTrue(wrote);self.assertEqual(usage,3)

    async def test_cancel(self):
        with patch("engineeringgraph.harness.Model",SlowModel):
            async with serve(handle,"127.0.0.1",0) as server:
                port=server.sockets[0].getsockname()[1]
                async with connect(f"ws://127.0.0.1:{port}") as ws:
                    await ws.send(json.dumps(TASK))
                    await asyncio.sleep(.05)
                    await ws.send(json.dumps({"type":"cancel","reason":"timeout"}))
                    msg=json.loads(await asyncio.wait_for(ws.recv(),2))
                    self.assertEqual(msg["type"],"done")

    async def test_mcp(self):
        seen=[]
        async def action(kind,timeout,**p):
            self.assertEqual(kind,"http");self.assertEqual(p["url"],"http://local.invalid/mcp/")
            req=json.loads(base64.b64decode(p["body_b64"]));seen.append(req["method"])
            if req["method"]=="initialize":
                result={"protocolVersion":"2025-03-26"};headers={"Mcp-Session-Id":"synthetic"}
            elif req["method"]=="notifications/initialized":
                return {"ok":True,"status":202,"headers":{}}
            elif req["method"]=="tools/list":
                self.assertEqual(p["headers"]["Mcp-Session-Id"],"synthetic")
                result={"tools":[{"name":"list_files","description":"List files","inputSchema":{"type":"object"}}]};headers={}
            else: result={"content":[{"type":"text","text":"ok"}]};headers={}
            body="data: "+json.dumps({"jsonrpc":"2.0","id":req["id"],"result":result})+"\n\n"
            return {"ok":True,"status":200,"headers":headers,"body_b64":base64.b64encode(body.encode()).decode()}
        mcp=MCP(action,[{"name":"apps","url":"http://local.invalid/mcp/"}])
        self.assertEqual((await mcp.list_tools("apps","list_files"))["tools"][0]["name"],"list_files")
        await mcp.call("apps","list_files",{})
        self.assertEqual(seen,["initialize","notifications/initialized","tools/list","tools/call"])

if __name__=="__main__": unittest.main()
