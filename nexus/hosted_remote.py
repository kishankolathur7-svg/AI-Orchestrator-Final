"""Operator-owned, authenticated OpenAI-compatible GPU route.

Never accept URLs, keys, or model IDs from tenant settings or HTTP requests.
The network client is the existing direct TLS-verifying, non-redirecting
provider transport. The central quota ledger is authoritative.
"""
import os
import threading
import urllib.parse
from dataclasses import dataclass, field
from .providers import Provider, remote_url, redact

ENV_KEYS=("NEXUS_REMOTE_GPU_ENABLED","NEXUS_REMOTE_GPU_URL","NEXUS_REMOTE_GPU_API_KEY",
          "NEXUS_REMOTE_GPU_MODEL","NEXUS_REMOTE_GPU_ALLOW_USERS",
          "NEXUS_REMOTE_GPU_DAILY_LIMIT","NEXUS_REMOTE_GPU_MAX_CONCURRENT",
          "NEXUS_REMOTE_GPU_MAX_OUTPUT_TOKENS","NEXUS_REMOTE_GPU_MAX_INPUT_CHARS")

def flag(name,default="false"):
    value=os.getenv(name,default).strip().lower()
    if value not in {"true","false"}:raise ValueError(name+" must be true or false.")
    return value=="true"

def integer(name,default,low,high):
    try:value=int(os.getenv(name,str(default)))
    except ValueError:raise ValueError(name+" must be an integer.") from None
    if not low<=value<=high:raise ValueError(f"{name} must be {low}–{high}.")
    return value

@dataclass(frozen=True)
class RemoteGPUConfig:
    url:str=field(repr=False)
    key:str=field(repr=False)
    model:str
    allow_users:bool=False
    daily_limit:int=100
    max_concurrent:int=2
    max_output_tokens:int=8192
    max_input_chars:int=64000

    @classmethod
    def from_env(cls):
        if not flag("NEXUS_REMOTE_GPU_ENABLED"):return None
        url=os.getenv("NEXUS_REMOTE_GPU_URL","").strip()
        key=os.getenv("NEXUS_REMOTE_GPU_API_KEY","")
        model=os.getenv("NEXUS_REMOTE_GPU_MODEL","").strip()
        # Require TLS even in development. A trusted server operator chooses
        # the exact HTTPS endpoint (including private DNS, if appropriate).
        if not remote_url(url) or urllib.parse.urlsplit(url).scheme!="https" or any(ord(c)<33 or ord(c)>126 for c in url) or "\\" in url:
            raise ValueError("NEXUS_REMOTE_GPU_URL must be a valid HTTPS /chat/completions endpoint without credentials or query.")
        if not 12<=len(key)<=2048 or any(ord(c)<33 or ord(c)>126 for c in key):
            raise ValueError("NEXUS_REMOTE_GPU_API_KEY must contain an endpoint access token (12–2048 printable characters).")
        if not model or len(model)>200 or any(ord(c)<32 or ord(c)==127 for c in model) or redact(model,{"REMOTE_API_KEY":key})!=model:
            raise ValueError("NEXUS_REMOTE_GPU_MODEL must be the exact model ID, without secrets.")
        if key in url:raise ValueError("Do not include the API key in the remote GPU URL.")
        return cls(url,key,model,flag("NEXUS_REMOTE_GPU_ALLOW_USERS"),
                   integer("NEXUS_REMOTE_GPU_DAILY_LIMIT",100,1,100000),
                   integer("NEXUS_REMOTE_GPU_MAX_CONCURRENT",2,1,4),
                   integer("NEXUS_REMOTE_GPU_MAX_OUTPUT_TOKENS",8192,128,16384),
                   integer("NEXUS_REMOTE_GPU_MAX_INPUT_CHARS",64000,1024,120000))

class RemoteGPU:
    def __init__(self,config):
        self.config=config
        self.slot=threading.BoundedSemaphore(config.max_concurrent)
        self.provider=Provider("remote",config.url,config.key,config.model,True,0,"",config.max_output_tokens)
    def access(self,summary):
        if summary["suspended"]:return False
        return summary["role"]=="admin" or (self.config.allow_users and summary["shared_enabled"] and summary["use_shared"])
    def shared_exhausted(self,summary):
        return summary["role"]!="admin" and (summary["used"]["shared"]>=summary["limits"]["shared"] or summary["shared_pool_remaining"]<=0)
    def redact(self,text):
        return redact(text,{"REMOTE_API_KEY":self.config.key})
