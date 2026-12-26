"""Model adapters for the injected PLE endpoint, no task-content logging."""
import asyncio
import json
import os
import time
import httpx

class ModelError(Exception):
    pass

def _tokens(value):
    try: return min(2**53-1,max(0,int(value or 0)))
    except (ValueError,TypeError,OverflowError): return 0

class Model:
    def __init__(self):
        self.name=os.environ.get("MODEL_NAME") or os.environ.get("MODEL_API","").split("/")[-1]
        self.base=os.environ.get("MODEL_BASE_URL") or os.environ.get("OPENAI_BASE_URL")
        self.key=os.environ.get("MODEL_API_KEY") or os.environ.get("OPENAI_API_KEY")
        self.native=bool(os.getenv("EG_NATIVE_CLAUDE","1")!="0" and self.name.startswith("claude") and os.environ.get("ANTHROPIC_BASE_URL") and
                         os.environ.get("ANTHROPIC_API_KEY"))
        if self.native:
            self.base=os.environ["ANTHROPIC_BASE_URL"]
            self.key=os.environ["ANTHROPIC_API_KEY"]
        if not self.name or not self.base or not self.key:
            raise ModelError("Missing evaluator model variables")
        self.http=httpx.AsyncClient(timeout=httpx.Timeout(connect=30,read=600,write=60,pool=30))
        self.max_tokens=int(os.environ.get("EG_MAX_OUTPUT_TOKENS","16000"))
        self.effort=os.environ.get("EG_REASONING_EFFORT","").strip()

    async def close(self): await self.http.aclose()

    async def post(self,path,payload,seconds):
        end=time.monotonic()+seconds
        for i in range(4):
            remaining=end-time.monotonic()
            if remaining<=0: raise asyncio.TimeoutError()
            headers=({"x-api-key":self.key,"anthropic-version":"2023-06-01"} if self.native
                     else {"Authorization":"Bearer "+self.key})
            try:
                response=await asyncio.wait_for(self.http.post(self.base.rstrip("/")+path,
                        headers=headers,json=payload),timeout=remaining)
                if response.status_code<400:
                    return response.json()
                if response.status_code not in (408,429) and response.status_code<500:
                    raise ModelError(f"Model HTTP {response.status_code}; check model/configuration")
                if i==3: raise ModelError(f"Model HTTP {response.status_code} after retry")
            except (httpx.TransportError,asyncio.TimeoutError):
                if i==3: raise ModelError("Model transport timeout")
            sleep=min(2**i*2,max(0,end-time.monotonic()))
            await asyncio.sleep(sleep)
        raise ModelError("Model request failed")

    @staticmethod
    def native_messages(messages):
        out=[]
        for m in messages:
            if m["role"]=="user":
                raw=m["content"]
                if isinstance(raw,str): blocks=[{"type":"text","text":raw}]
                else:
                    blocks=[]
                    for b in raw:
                        if b["type"]=="text": blocks.append(b)
                        elif b["type"]=="image_url":
                            url=b["image_url"]["url"]
                            media,data=url[5:].split(";base64,",1)
                            blocks.append({"type":"image","source":{"type":"base64","media_type":media,"data":data}})
                role="user"
            elif m["role"]=="assistant":
                role="assistant"
                if "_native" in m:
                    blocks=m["_native"]
                else:
                    blocks=[]
                    if m.get("content"): blocks.append({"type":"text","text":m["content"]})
                    for c in m.get("tool_calls",[]):
                        blocks.append({"type":"tool_use","id":c["id"],"name":c["function"]["name"],
                                       "input":json.loads(c["function"]["arguments"])})
            elif m["role"]=="tool":
                role="user"
                blocks=[{"type":"tool_result","tool_use_id":m["tool_call_id"],"content":m["content"]}]
            else: continue
            if out and out[-1]["role"]==role:
                out[-1]["content"].extend(blocks)
            else:
                out.append({"role":role,"content":list(blocks)})
        # Cache the most recent eligible user block. Never mutate stored history.
        out=json.loads(json.dumps(out))
        if out and out[-1]["role"]=="user" and out[-1]["content"]:
            b=out[-1]["content"][-1]
            if b["type"] in ("text","tool_result","image"):
                b["cache_control"]={"type":"ephemeral"}
        return out

    async def complete(self,system,messages,tools,seconds):
        if self.native:
            data={"model":self.name,"max_tokens":self.max_tokens,
                  "system":[{"type":"text","text":system,"cache_control":{"type":"ephemeral"}}],
                  "messages":self.native_messages(messages),
                  "tools":[{"name":t["function"]["name"],"description":t["function"]["description"],
                            "input_schema":t["function"]["parameters"]} for t in tools]}
            # Native Claude defaults are provided by PLE proxy. Optional adaptive effort is
            # intentionally applied only on the OpenAI-compatible path.
            raw=await self.post("/v1/messages",data,seconds)
            blocks=raw.get("content",[])
            text="\n".join(b.get("text","") for b in blocks if b.get("type")=="text")
            calls=[{"id":b["id"],"type":"function","function":{"name":b["name"],
                       "arguments":json.dumps(b.get("input",{}),ensure_ascii=False)}}
                       for b in blocks if b.get("type")=="tool_use"]
            msg={"role":"assistant","content":text,"_native":blocks}
            if calls: msg["tool_calls"]=calls
            u=raw.get("usage") or {}
            cache=_tokens(u.get("cache_read_input_tokens"))
            inp=_tokens(u.get("input_tokens"))+cache+_tokens(u.get("cache_creation_input_tokens"))
            return msg,{"input_tokens":_tokens(inp),"output_tokens":_tokens(u.get("output_tokens")),
                        "cache_read_tokens":cache}
        payload={"model":self.name,"messages":[{"role":"system","content":system}]+
                  [{k:v for k,v in m.items() if not k.startswith("_")} for m in messages],
                  "tools":tools,"tool_choice":"auto","max_tokens":self.max_tokens}
        if self.effort: payload["reasoning_effort"]=self.effort
        raw=await self.post("/chat/completions",payload,seconds)
        try:
            incoming=raw["choices"][0]["message"]
        except (KeyError,IndexError,TypeError) as e: raise ModelError("Unexpected model response schema") from e
        msg={"role":"assistant","content":incoming.get("content") or ""}
        if incoming.get("tool_calls"):
            msg["tool_calls"]=[{"id":c["id"],"type":"function","function":c["function"]}
                               for c in incoming["tool_calls"]]
        u=raw.get("usage") or {}
        return msg,{"input_tokens":_tokens(u.get("prompt_tokens")),"output_tokens":_tokens(u.get("completion_tokens")),
                    "cache_read_tokens":_tokens((u.get("prompt_tokens_details") or {}).get("cached_tokens"))}
