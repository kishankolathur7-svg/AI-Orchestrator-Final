"""One operator-configured OpenVINO engine per hosted process.

No account can specify a model directory, device, or an external endpoint.
The shared engine has exactly one active generation; competing requests fail
fast instead of silently queueing or loading duplicate copies of the model.
"""
import os
import pathlib
import threading
from dataclasses import dataclass, field
from .models import LocalGateway, ModelError

ENV_KEYS=("NEXUS_OPENVINO_MODEL_DIR","NEXUS_OPENVINO_DEVICE",
          "NEXUS_OPENVINO_ALLOW_USERS","NEXUS_OPENVINO_MAX_TOKENS",
          "NEXUS_OPENVINO_MAX_INPUT_CHARS")

@dataclass(frozen=True)
class HostedOpenVINOConfig:
    directory: pathlib.Path=field(repr=False)
    device: str="GPU"
    allow_users: bool=False
    max_tokens: int=2048
    max_input_chars: int=24000

    @classmethod
    def from_env(cls):
        path=os.getenv("NEXUS_OPENVINO_MODEL_DIR","").strip()
        if not path:return None
        directory=pathlib.Path(path).expanduser().resolve()
        if not (directory.is_dir() and (directory/"openvino_model.xml").is_file()):
            raise ValueError("NEXUS_OPENVINO_MODEL_DIR must contain openvino_model.xml.")
        device=os.getenv("NEXUS_OPENVINO_DEVICE","GPU").strip().upper()
        if device not in {"CPU","GPU","NPU"}:raise ValueError("Invalid NEXUS_OPENVINO_DEVICE.")
        allow=os.getenv("NEXUS_OPENVINO_ALLOW_USERS","false").strip().lower()
        if allow not in {"true","false"}:raise ValueError("NEXUS_OPENVINO_ALLOW_USERS must be true or false.")
        try:
            tokens=int(os.getenv("NEXUS_OPENVINO_MAX_TOKENS","2048"))
            chars=int(os.getenv("NEXUS_OPENVINO_MAX_INPUT_CHARS","24000"))
        except ValueError:raise ValueError("Invalid OpenVINO resource limits.") from None
        if not 128<=tokens<=2048 or not 1024<=chars<=64000:
            raise ValueError("OpenVINO limits: 128–2048 output tokens, 1024–64000 input characters.")
        return cls(directory,device,allow=="true",tokens,chars)

class HostedOpenVINO:
    def __init__(self,config):
        self.config=config
        self.engine=LocalGateway()
        self.slot=threading.Lock()
    def available(self,summary):
        return not summary["suspended"] and (summary["role"]=="admin" or self.config.allow_users)
    def generate(self,messages,limit):
        # Slot admission and quota reservation are handled by HostedGateway.
        if sum(len(m["content"]) for m in messages)>self.config.max_input_chars:
            raise ModelError("Local input exceeds the operator's context size limit. Select less project context.","context")
        try:
            return self.engine.generate({"provider":"openvino","model_path":str(self.config.directory),
                                         "device":self.config.device,"max_tokens":min(limit,self.config.max_tokens)},messages)
        except Exception as e:
            # Discard a possibly contaminated native chat session after failure.
            self.engine.pipe=None
            self.engine.pipe_key=None
            code=getattr(e,"code","unavailable")
            # Never expose native error strings, filesystem paths, or prompts to accounts.
            raise ModelError("Server OpenVINO inference failed. Check the model, OpenVINO installation and device on the server.",
                             code if code in {"truncated","unavailable"} else "unavailable") from None
