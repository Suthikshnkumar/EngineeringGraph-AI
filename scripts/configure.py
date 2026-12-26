#!/usr/bin/env python3
"""Configure one sponsored model and ablation mode BEFORE an official run."""
import argparse
import re
from pathlib import Path

MODELS=("claude-opus-5-5","gemini-4-argon","gemini-3.8-flash","gemini-3.1-pro-preview",
        "gpt-oss-120b","glm-5.2","gemma-4-26b","llama-4-maverick")
p=argparse.ArgumentParser(description=__doc__)
p.add_argument("--model",choices=MODELS,required=True)
p.add_argument("--mode",choices=("baseline","graph","verify","full"),default="full")
p.add_argument("--turns",type=int,default=200)
p.add_argument("--output-tokens",type=int,default=16000)
args=p.parse_args()
if not 3<=args.turns<=500 or not 1024<=args.output_tokens<=32000:
    p.error("turns 3–500, output tokens 1024–32000")
file=Path(__file__).resolve().parents[1]/"submission.yaml"
s=file.read_text()
changes={r"^model_api:.*$":f"model_api: google-cloud/{args.model}",
         r'^  EG_MODE:.*$':f'  EG_MODE: "{args.mode}"',
         r'^  EG_MAX_TURNS:.*$':f'  EG_MAX_TURNS: "{args.turns}"',
         r'^  EG_MAX_OUTPUT_TOKENS:.*$':f'  EG_MAX_OUTPUT_TOKENS: "{args.output_tokens}"'}
for pattern,replacement in changes.items():
    s,n=re.subn(pattern,replacement,s,flags=re.M)
    if n!=1: raise SystemExit("Unexpected config structure; no changes saved.")
file.write_text(s)
print("Updated submission.yaml. Commit configuration before evaluation; regenerate artifacts after every harness/config change.")
