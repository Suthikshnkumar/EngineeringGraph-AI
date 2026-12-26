"""Constraint-first orchestration and bounded protocol tool routing."""
from __future__ import annotations
import asyncio
import base64
import json
import os
import shlex
import time
from pathlib import Path

from .graph import Graph
from .mcp import MCP
from .model import Model, ModelError
from .protocol import StopTask

ROOT=Path(__file__).resolve().parent.parent
MAX_TEXT=45000

def bounded(text,limit=MAX_TEXT):
    if len(text)<=limit: return text
    return text[:limit*3//4]+"\n[truncated: request targeted sections]\n"+text[-limit//4:]

def stringify(value,limit=MAX_TEXT):
    return bounded(json.dumps(value,ensure_ascii=False,default=str,allow_nan=False),limit)

def schema(name,desc,properties,required=None):
    return {"type":"function","function":{"name":name,"description":desc,
            "parameters":{"type":"object","properties":properties,
                          "required":list(properties) if required is None else required,
                          "additionalProperties":False}}}

S={"type":"string"}; N={"type":"number"}; I={"type":"integer"}; B={"type":"boolean"}; O={"type":"object"}

COMMON=[
 schema("exec","Run a shell command in the isolated TASK container, not the harness. Use targeted output and bounded timeout.",
        {"command":S,"timeout_sec":I},["command"]),
 schema("read_text","Read a project text file via protocol, optional line range. For binary formats use exec/parser.",
        {"path":S,"start_line":I,"max_lines":I},["path"]),
 schema("write_text","Write UTF-8 task file at requested path; use exec for binary formats.",
        {"path":S,"text":S,"append":B},["path","text"]),
 schema("view_image","View a PNG/JPEG task file (up to 1.5 MB; resize via exec if larger).",
        {"path":S}),
 schema("mcp_list","Find authorized task MCP tools; query exact name for full schema.",
        {"server":S,"query":S}),
 schema("mcp_call","Invoke a declared task MCP tool with JSON arguments.",
        {"server":S,"name":S,"arguments":O}),
 schema("check_artifact","Check existence, size and basic container integrity of an actual requested output file.",
        {"path":S}),
 schema("checkpoint","Keep a bounded working summary: sources, required paths, candidate, open problems and next step.",
        {"summary":S}),
 schema("finish","Finish after writing and reviewing deliverables, with honest final summary including exact paths.",
        {"summary":S}),
]
GRAPH=[
 schema("graph_variable","Register/update sourced scalar or candidate design variable. Use units: e.g. mm, kN, MPa, A, V, ohm, m^3/s, 1. Keep sources or assumptions explicit.",
        {"name":S,"value":N,"unit":S,"evidence":S}),
 schema("graph_constraint","Register immutable engineering requirement with unique ID, source and arithmetic expressions. Use <=, >=, ==, <, > or external (unknown/non-numerical). Expressions use variables, unit names, + - * / ** abs sqrt min max. Example demand <= capacity. Do not omit external hard requirements.",
        {"id":S,"lhs":S,"op":S,"rhs":S,"hard":B,"evidence":S,"description":S}),
 schema("graph_state","Inspect registered variables, evidence, constraints and dependencies.",{}),
]
VERIFY=[schema("graph_verify","Recompute all registered numerical constraints with dimension validation. Unknown is not pass.",{})]
OPT=[schema("graph_optimize","Enumerate at most 5000 combinations of provided candidate variables in their declared units, minimize arithmetic objective subject to all registered hard checks. Does not apply candidate, verify external engineering laws or edit files.",
        {"candidates":{"type":"object","additionalProperties":{"type":"array","items":N}},
         "objective":S})]

ARTIFACT_TEST=r"""
import json, os, sys, zipfile
p = sys.argv[1]
r={'path':p,'exists':os.path.isfile(p)}
if r['exists']:
    r['size']=os.path.getsize(p)
    r['nonempty']=r['size']>0
    ext=os.path.splitext(p)[1].lower()
    if ext in ('.docx','.xlsx','.pptx','.zip'):
        try:
            with zipfile.ZipFile(p) as z:
                bad=z.testzip()
                members=set(z.namelist())
                required={'.docx':'word/document.xml','.xlsx':'xl/workbook.xml','.pptx':'ppt/presentation.xml'}.get(ext)
                r['container_ok']=bad is None and (required is None or required in members)
        except Exception: r['container_ok']=False
    elif ext=='.pdf':
        with open(p,'rb') as f: r['container_ok']=f.read(5)==b'%PDF-'
    elif ext=='.json' and r['size']<=20000000:
        try:
            with open(p,encoding='utf-8') as f: json.load(f)
            r['container_ok']=True
        except Exception: r['container_ok']=False
    elif ext=='.ifc':
        with open(p,'rb') as f: r['container_ok']=b'ISO-10303-21' in f.read(2048)
    else: r['container_ok']=None
print(json.dumps(r))
"""

class Runner:
    def __init__(self, bridge, task, model=None):
        self.b=bridge; self.task=task; self.graph=Graph()
        self.mode=os.getenv("EG_MODE","full")
        if self.mode not in ("baseline","graph","verify","full"): raise ValueError("Invalid EG_MODE")
        limits=task.get("limits") or {}
        self.duration=max(1,int(limits.get("agent_timeout_sec",21600)))
        self.exec_limit=max(1,int(limits.get("exec_timeout_sec",600)))
        self.max_write=int(limits.get("max_write_bytes",10000000))
        self.start=time.monotonic(); self.end=self.start+self.duration
        self.reserve=min(float(os.getenv("EG_FINAL_RESERVE_SEC","420")),max(0,self.duration*.20))
        self.max_turns=max(1,int(os.getenv("EG_MAX_TURNS","200")))
        self.context_chars=max(30000,int(os.getenv("EG_CONTEXT_CHARS","220000")))
        self.model=model or Model()
        self.mcp=MCP(self.action,task.get("mcp_servers") or [])
        self.memory="No working checkpoint yet."
        self.artifacts={}
        self.last_summary=""
        self.finished=False
        self.turns=0
        self.image=None
        self.failures=0
        self.system=(ROOT/"prompts/system.md").read_text()
        mode_prompt={
            "baseline":"Use a conventional plan-execute-review loop. No graph tools.",
            "graph":"Build the evidence-linked graph early; use it as a dependency and requirement register. No dedicated numerical graph verifier.",
            "verify":"Build the graph and independently run graph_verify after updates. Resolve hard failures first. Use external solver scripts for richer checks.",
            "full":"Build graph from task-grounded evidence. First find a feasible candidate, independently recompute graph_verify, selectively repair failures, then optimize cost under constraints. Use graph_optimize only for small enumerations where its assumptions apply. Recheck actual artifacts and external requirements after optimization. Adapt effort to outstanding checks."
        }[self.mode]
        self.system+="\n\nActive experiment: "+mode_prompt
        self.original={"role":"user","content":task["instruction"]+"\n\nTask working directory: "+str(task.get("workdir","/app"))+
                       "\nAvailable MCP server names: "+", ".join(self.mcp.servers)}
        self.messages=[self.original]
        self.tools=COMMON+(GRAPH if self.mode!="baseline" else [])+(VERIFY if self.mode in ("verify","full") else [])+(OPT if self.mode=="full" else [])
        self.allowed={t["function"]["name"] for t in self.tools}

    def remaining(self): return max(0,self.end-time.monotonic())

    async def action(self,kind,timeout=120,**args):
        left=self.remaining()-2
        if left<=0: raise StopTask("deadline")
        timeout=min(float(timeout),left)
        if kind in ("exec","http"):
            execution=min(self.exec_limit,max(1,int(timeout-2)))
            args["timeout_sec"]=execution
        return await self.b.action(kind,timeout=max(.1,timeout),**args)

    async def tool(self,name,args):
        if name not in self.allowed: raise ValueError("Tool not enabled in this experiment")
        if not isinstance(args,dict): raise ValueError("Arguments must be a JSON object")
        if name=="exec":
            return await self.action("exec",min(self.exec_limit+10,max(5,int(args.get("timeout_sec",120))+5)),
                                     command=args["command"])
        if name in ("read_text","view_image"):
            reply=await self.action("read_file",120,path=args["path"])
            if not reply.get("ok",False): return {"ok":False,"error":reply.get("error","read failed")}
            if reply.get("truncated"): return {"ok":False,"error":"File truncated; use targeted exec reads"}
            data=base64.b64decode(reply.get("content_b64",""))
            if name=="view_image":
                if len(data)>1500000: return {"ok":False,"error":"Resize to <1.5 MB with task tools"}
                mime="image/png" if data.startswith(b"\x89PNG\r\n\x1a\n") else "image/jpeg" if data.startswith(b"\xff\xd8\xff") else None
                if mime is None: return {"ok":False,"error":"Expected PNG or JPEG"}
                self.image={"type":"image_url","image_url":{"url":f"data:{mime};base64,"+base64.b64encode(data).decode()}}
                return {"ok":True,"note":"Image attached in a user message after the tool-call batch."}
            if b"\x00" in data[:4096]: return {"ok":False,"error":"Binary file; use appropriate parser"}
            lines=data.decode("utf-8","replace").splitlines()
            start=max(1,int(args.get("start_line",1)))
            count=max(1,min(3000,int(args.get("max_lines",400))))
            return {"line_count":len(lines),"start_line":start,"text":bounded("\n".join(
                       f"{i}: {line}" for i,line in enumerate(lines[start-1:start-1+count],start)),MAX_TEXT-1000)}
        if name=="write_text":
            data=args["text"].encode("utf-8")
            if len(data)>min(self.max_write,9000000): raise ValueError("Write too large; split into parts")
            return await self.action("write_file",120,path=args["path"],content_b64=base64.b64encode(data).decode(),
                                     append=bool(args.get("append",False)))
        if name=="mcp_list": return await self.mcp.list_tools(args["server"],args["query"])
        if name=="mcp_call": return await self.mcp.call(args["server"],args["name"],args["arguments"])
        if name=="check_artifact":
            path=args["path"]
            command="python3 -c "+shlex.quote(ARTIFACT_TEST)+" "+shlex.quote(path)
            reply=await self.action("exec",120,command=command)
            if reply.get("exit_code")!=0:
                # Minimal containers may lack Python. Existence-only fallback.
                reply=await self.action("exec",30,command="test -f "+shlex.quote(path)+" && wc -c < "+shlex.quote(path))
                try: result={"path":path,"exists":reply.get("exit_code")==0,"size":int(reply["output"].strip()),
                             "container_ok":None}
                except (KeyError,ValueError,TypeError): result={"path":path,"exists":False}
            else:
                try: result=json.loads(reply["output"].strip().splitlines()[-1])
                except (ValueError,IndexError): result={"path":path,"exists":False,"error":"Could not parse validation"}
            self.artifacts[path]=result
            return result
        if name=="checkpoint":
            self.memory=bounded(args["summary"],18000)
            return {"ok":True}
        if name=="finish":
            self.last_summary=bounded(args["summary"],20000)
            self.finished=True
            return {"ok":True}
        if name=="graph_variable":
            return self.graph.set_variable(args["name"],args["value"],args["unit"],args["evidence"])
        if name=="graph_constraint":
            result=self.graph.add_constraint(**args)
            if self.mode=="graph": return {"id":args["id"],"dependencies":self.graph.constraints[args["id"]]["dependencies"]}
            return result
        if name=="graph_state":
            snapshot=self.graph.snapshot()
            if self.mode=="graph": snapshot.pop("verification",None)
            return snapshot
        if name=="graph_verify": return self.graph.check()
        if name=="graph_optimize": return self.graph.optimize(args["candidates"],args["objective"])
        raise ValueError("Unknown tool")

    def state_note(self):
        note=f"Time remaining: {int(self.remaining())} s; turns remaining: {self.max_turns-self.turns}."
        if self.mode in ("verify","full"):
            result=self.graph.check()
            note+=" Registered constraint status: "+stringify(result["counts"],1000)
            unresolved=[r["id"] for r in result["checks"] if r["status"]!="pass" and r["hard"]]
            note+="; unresolved hard IDs: "+", ".join(unresolved[:30])
        note+="; confirmed artifact paths: "+", ".join(p for p,a in self.artifacts.items() if a.get("exists") and a.get("size",0)>0 and a.get("container_ok") is not False)
        return bounded(note,4500)

    def compact(self):
        def size(m):
            if isinstance(m.get("content"),list):
                # Base64 bytes are transport encoding, not text-context tokens.
                return sum(6000 if b.get("type")=="image_url" else len(json.dumps(b)) for b in m["content"])
            return len(json.dumps(m,ensure_ascii=False,default=str))
        if sum(size(m) for m in self.messages)<=self.context_chars: return
        # Keep the original instruction, a coherent suffix of complete call
        # batches, and explicit checkpoint. Never retain an orphan tool result.
        groups=[]; current=[]
        for m in self.messages[1:]:
            if m["role"]=="assistant" and current:
                groups.append(current);current=[]
            current.append(m)
        if current: groups.append(current)
        kept=[]; used=size(self.original)+len(self.memory)+6000
        for group in reversed(groups):
            n=sum(size(m) for m in group)
            if used+n>self.context_chars*.8: break
            kept[:0]=group;used+=n
        memo={"role":"user","content":"Context compacted. Persistent checkpoint:\n"+self.memory+
              "\n"+self.state_note()+"\nUse graph_state and project files to recover missing detail; continue without inventing facts."}
        # Anthropic expects user first; OpenAI permits consecutive user messages.
        self.messages=[self.original,memo]+kept

    def final(self):
        summary=self.last_summary or "Task stopped before a final model summary. Intermediate files may exist; not certified."
        checked=[p for p,a in self.artifacts.items() if a.get("exists") and a.get("size",0)>0 and a.get("container_ok") is not False]
        if checked: summary+="\nFiles checked for basic integrity: "+", ".join(checked)
        if self.mode in ("verify","full") and self.graph.constraints:
            r=self.graph.check()
            summary+="\nRegistered arithmetic checks: "+stringify(r["counts"],500)+". Not a certification of engineering safety."
        return bounded(summary,25000)

    async def run(self):
        final_phase=False; plain_count=0
        try:
            while not self.finished and self.turns<self.max_turns:
                if self.b.cancelled.is_set() or self.remaining()<=3: break
                if not final_phase and (self.remaining()<self.reserve or self.turns>=self.max_turns-3):
                    final_phase=True
                    self.messages.append({"role":"user","content":"Finalize now. Preserve the best existing candidate, finish requested files and validate them. Avoid risky new optimization. "+self.state_note()})
                elif self.mode=="full" and self.turns and self.turns%8==0:
                    self.messages.append({"role":"user","content":"Progress governor: "+self.state_note()+
                                          ". Revisit unresolved hard checks first, then improve objective only if feasible. Checkpoint before long work."})
                self.compact()
                available=self.remaining()-2
                if available<=0: break
                # Quiet long provider turns are allowed, but reserve wall time for files.
                turn_budget=min(600,available if final_phase else max(8,available-self.reserve))
                turn_budget=min(available,turn_budget)
                self.turns+=1
                try:
                    msg,usage=await self.b.interruptible(
                        self.model.complete(self.system,self.messages,self.tools,turn_budget),turn_budget)
                except asyncio.TimeoutError:
                    if self.remaining()<=4: break
                    self.messages.append({"role":"user","content":"Previous model turn exceeded its budget. Use a shorter direct action and prioritize existing artifacts."})
                    self.failures+=1
                    if self.failures>=3: break
                    continue
                await self.b.send({"type":"usage","model":self.model.name,**usage})
                self.messages.append(msg)
                calls=msg.get("tool_calls") or []
                if not calls:
                    self.last_summary=bounded(str(msg.get("content","")),20000) or self.last_summary
                    if plain_count or final_phase: break
                    plain_count+=1
                    self.messages.append({"role":"user","content":"Before finishing, ensure requested artifacts are actually saved at the exact paths, check them, then call finish. If already completed, summarize them."})
                    continue
                plain_count=0
                images=[]
                for call in calls:
                    if self.b.cancelled.is_set() or self.remaining()<=2: raise StopTask("deadline")
                    self.image=None
                    try:
                        args=json.loads(call["function"].get("arguments") or "{}")
                        result=await self.tool(call["function"]["name"],args)
                        content=stringify(result)
                    except StopTask: raise
                    except asyncio.TimeoutError: content='{"ok":false,"error":"Tool timeout; inspect persisted work, use shorter steps"}'
                    except Exception as e:
                        content=stringify({"ok":False,"error":str(e)[:1000]})
                    self.messages.append({"role":"tool","tool_call_id":call["id"],"content":content})
                    if self.image is not None: images.append(self.image)
                if images:
                    # Avoid repeatedly sending old full-resolution image encodings.
                    for old in self.messages:
                        if old.get("role")=="user" and isinstance(old.get("content"),list):
                            old["content"]=[b if b.get("type")!="image_url" else
                                            {"type":"text","text":"[Earlier image omitted; re-open source if needed.]"} for b in old["content"]]
                    images=images[-2:]
                    self.messages.append({"role":"user","content":[{"type":"text","text":"Images from the last tool batch:"}]+images})
        except (StopTask,asyncio.TimeoutError):
            pass
        except ModelError:
            if not self.last_summary: self.last_summary="Model request failed; existing deliverables, if any, were preserved."
        finally:
            await self.model.close()
        return self.final()
