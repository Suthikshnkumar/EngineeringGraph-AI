"""Streamable HTTP MCP through the evaluator only; lazy discovery."""
import base64
import json

class MCP:
    def __init__(self, action, servers):
        self.action=action
        self.servers={s["name"]:s["url"] for s in servers if "name" in s and "url" in s}
        self.sessions={}
        self.serial=0
        self.catalogs={}

    @staticmethod
    def decode(body):
        try: return json.loads(body)
        except (ValueError,TypeError):
            frames=[]
            for event in body.replace("\r\n","\n").split("\n\n"):
                data="\n".join(l[5:].lstrip() for l in event.splitlines() if l.startswith("data:"))
                if data:
                    try: frames.append(json.loads(data))
                    except ValueError: pass
            if not frames: raise ValueError("MCP returned no JSON response")
            return next((m for m in reversed(frames) if "result" in m or "error" in m),frames[-1])

    async def rpc(self,server,method,params=None,notification=False):
        if server not in self.servers: raise ValueError("Unknown MCP server")
        self.serial+=1
        payload={"jsonrpc":"2.0","method":method}
        if params is not None: payload["params"]=params
        if not notification: payload["id"]=self.serial
        headers={"Accept":"application/json, text/event-stream","Content-Type":"application/json"}
        headers.update(self.sessions.get(server,{}))
        reply=await self.action("http",120, url=self.servers[server],method="POST",headers=headers,
                                body_b64=base64.b64encode(json.dumps(payload).encode()).decode())
        if not reply.get("ok",True) or int(reply.get("status",500))>=400:
            raise ValueError(f"MCP HTTP failed ({reply.get('status','unknown')})")
        if reply.get("truncated"): raise ValueError("MCP response truncated")
        if notification: return {}
        msg=self.decode(base64.b64decode(reply.get("body_b64","")).decode("utf-8","replace"))
        if "error" in msg: raise ValueError("MCP JSON-RPC error: "+str(msg["error"])[:700])
        result=msg.get("result",{})
        if method=="initialize":
            response_headers={str(k).lower():v for k,v in (reply.get("headers") or {}).items()}
            meta={"MCP-Protocol-Version":result.get("protocolVersion","2025-03-26")}
            if "mcp-session-id" in response_headers: meta["Mcp-Session-Id"]=response_headers["mcp-session-id"]
            self.sessions[server]=meta
        return result

    async def initialize(self,server):
        if server not in self.sessions:
            await self.rpc(server,"initialize",{"protocolVersion":"2025-03-26","capabilities":{},
                           "clientInfo":{"name":"engineeringgraph-ai","version":"1.0.0"}})
            await self.rpc(server,"notifications/initialized",notification=True)

    async def list_tools(self,server,query):
        await self.initialize(server)
        if server not in self.catalogs:
            tools=[]; cursor=None
            for _ in range(20):
                result=await self.rpc(server,"tools/list",{"cursor":cursor} if cursor else {})
                tools.extend(result.get("tools",[]))
                cursor=result.get("nextCursor")
                if not cursor: break
            self.catalogs[server]=tools
        tools=self.catalogs[server]
        q=query.lower().split()
        ranked=sorted(tools,key=lambda t:sum(word in (t.get("name","")+" "+t.get("description","")).lower()
                                               for word in q),reverse=True)
        # First search returns names and abbreviated schemas; use exact name to retrieve detail.
        exact=[t for t in ranked if t.get("name")==query]
        if exact: return {"total":len(tools),"tools":exact}
        return {"total":len(tools),"tools":[{"name":t.get("name"),"description":t.get("description","")[:500],
                   "required":t.get("inputSchema",{}).get("required",[])} for t in ranked[:35]],
                "note":"Search exact tool name to get full input schema."}

    async def call(self,server,name,arguments):
        await self.initialize(server)
        return await self.rpc(server,"tools/call",{"name":name,"arguments":arguments})
