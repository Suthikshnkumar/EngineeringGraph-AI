import json
import os
import unittest
from unittest.mock import patch
import httpx
from engineeringgraph.model import Model

class ModelTests(unittest.IsolatedAsyncioTestCase):
    async def test_openai_request(self):
        env={"MODEL_NAME":"gemini-4-argon","MODEL_BASE_URL":"https://model.invalid/v1","MODEL_API_KEY":"dummy-test"}
        with patch.dict(os.environ,env,clear=True):
            model=Model()
            await model.http.aclose()
            def handler(req):
                self.assertEqual(req.url.path,"/v1/chat/completions")
                p=json.loads(req.content)
                self.assertEqual(p["model"],"gemini-4-argon")
                self.assertNotIn("temperature",p)
                return httpx.Response(200,json={"choices":[{"message":{"content":"done"}}],
                      "usage":{"prompt_tokens":10,"completion_tokens":2,"prompt_tokens_details":{"cached_tokens":3}}})
            model.http=httpx.AsyncClient(transport=httpx.MockTransport(handler))
            msg,u=await model.complete("system",[{"role":"user","content":"test"}],[],5)
            self.assertEqual(msg["content"],"done")
            self.assertEqual(u,{"input_tokens":10,"output_tokens":2,"cache_read_tokens":3})
            await model.close()

    async def test_native_claude(self):
        env={"MODEL_NAME":"claude-opus-5-5","ANTHROPIC_BASE_URL":"https://model.invalid","ANTHROPIC_API_KEY":"dummy-test"}
        with patch.dict(os.environ,env,clear=True):
            model=Model();await model.http.aclose()
            def handler(req):
                self.assertEqual(req.url.path,"/v1/messages")
                p=json.loads(req.content)
                self.assertEqual(p["system"][0]["cache_control"]["type"],"ephemeral")
                self.assertNotIn("temperature",p)
                return httpx.Response(200,json={"content":[{"type":"tool_use","id":"t","name":"exec","input":{"command":"ls"}}],
                      "usage":{"input_tokens":2,"output_tokens":4,"cache_read_input_tokens":10,"cache_creation_input_tokens":5}})
            model.http=httpx.AsyncClient(transport=httpx.MockTransport(handler))
            msg,u=await model.complete("system",[{"role":"user","content":"test"}],[],5)
            self.assertEqual(msg["tool_calls"][0]["id"],"t")
            self.assertEqual(u["input_tokens"],17)
            native=Model.native_messages([{"role":"user","content":"test"},msg,
                        {"role":"tool","tool_call_id":"t","content":"ok"}])
            self.assertEqual(native[-1]["content"][0]["type"],"tool_result")
            await model.close()

if __name__=="__main__": unittest.main()
