"""Optional, local-only Docker test runner. Never falls back to host execution."""
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import threading
import uuid

SUITES={
 "python":("python:3.12-slim",["python","-B","-m","unittest","discover","-s","tests","-v"]),
 "node":("node:22-alpine",["node","--test"])
}
MAX_OUTPUT=24_000

def count_tests(stack,output,code):
    if code!=0:return "failed",0
    patterns={"python":r"Ran (\d+) tests? in","node":r"(?m)^# tests (\d+)\s*$"}
    m=re.findall(patterns[stack],output)
    count=int(m[-1]) if m else 0
    # Empty suites or missing recognizable output do not earn a pass.
    if not count:return "no_tests",0
    return "passed",count

_RUNNER_SLOT=threading.BoundedSemaphore(1)
def run_suite(files,stack,timeout=90):
    # Bounded local resource footprint across test requests.
    if not _RUNNER_SLOT.acquire(blocking=False):
        raise RuntimeError("Another isolated test is active. Retry after it finishes.")
    try:return _run_suite(files,stack,timeout)
    finally:_RUNNER_SLOT.release()

def _run_suite(files,stack,timeout=90):
    if stack not in SUITES:raise ValueError("Unsupported test suite.")
    docker=shutil.which("docker")
    if not docker:raise RuntimeError("Docker CLI not installed. Install Docker Desktop or export the staged work and test it yourself. No host execution was attempted.")
    image,command=SUITES[stack]
    # Ignore any remote Docker context or DOCKER_HOST from user environment.
    host="npipe:////./pipe/docker_engine" if os.name=="nt" else "unix:///var/run/docker.sock"
    name="nexus-test-"+uuid.uuid4().hex[:12]
    with tempfile.TemporaryDirectory(prefix="nexus-isolated-") as tmp:
        root=pathlib.Path(tmp);src=root/"source";src.mkdir();config=root/"docker-config";config.mkdir()
        env={k:v for k,v in os.environ.items() if k.upper() in {"PATH","SYSTEMROOT","WINDIR","TEMP","TMP","HOME","USERPROFILE","PROGRAMFILES","PROGRAMDATA","SYSTEMDRIVE","COMSPEC"}}
        env["DOCKER_CONFIG"]=str(config)
        prefix=[docker,"--host",host]
        try:
            inspect=subprocess.run(prefix+["image","inspect",image],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=12)
        except (OSError,subprocess.TimeoutExpired) as e:raise RuntimeError("Local Docker engine not available: "+str(e)) from e
        if inspect.returncode:raise RuntimeError(f"Local Docker image {image} is missing or the engine is unavailable. Pull this image manually if you trust it. Nexus will not download it.")
        # Only known, previously validated snapshot paths are accepted; never mount original project.
        total=0
        for key,value in files.items():
            if not isinstance(key,str) or not isinstance(value,str) or "\\" in key or ":" in key or any(p in ("",".","..") for p in key.split("/")):raise ValueError("Invalid sandbox path.")
            target=src.joinpath(*key.split("/"))
            if not target.resolve().is_relative_to(src.resolve()):raise ValueError("Invalid sandbox path.")
            payload=value.encode("utf-8");total+=len(payload)
            if total>6_000_000:raise ValueError("Sandbox snapshot too large.")
            target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(payload)
        # Temp directory path is not an arbitrary user-provided Docker mount.
        if "," in str(src):raise ValueError("Temporary directory path contains a comma; cannot mount safely.")
        cmd=prefix+["run","--name",name,"--rm","--pull=never","--network","none","--read-only",
              "--cap-drop","ALL","--security-opt","no-new-privileges","--pids-limit","128","--memory","768m","--cpus","1.5",
              "--user","65534:65534","--tmpfs","/tmp:rw,nosuid,nodev,size=64m",
              "--mount",f"type=bind,source={src.resolve()},target=/workspace,readonly",
              "--workdir","/workspace","--env","PYTHONDONTWRITEBYTECODE=1","--env","HOME=/tmp",
              "--env","NODE_OPTIONS=","--entrypoint",command[0],image]+command[1:]
        proc=None;output=bytearray();tail=bytearray()
        try:
            proc=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,env=env,cwd=str(root),shell=False)
            def drain():
                while True:
                    chunk=proc.stdout.read(4096)
                    if not chunk:break
                    if len(output)<MAX_OUTPUT//2:output.extend(chunk[:MAX_OUTPUT//2-len(output)])
                    tail.extend(chunk)
                    if len(tail)>MAX_OUTPUT//2:del tail[:-MAX_OUTPUT//2]
            reader=threading.Thread(target=drain,daemon=True);reader.start()
            try:code=proc.wait(timeout=timeout);timed_out=False
            except subprocess.TimeoutExpired:
                timed_out=True;proc.kill();proc.wait(timeout=5);code=None
            reader.join(timeout=3)
            text=bytes(output).decode("utf-8",errors="replace")
            last=bytes(tail).decode("utf-8",errors="replace")
            if last and last not in text:text+="\n… output tail …\n"+last
            if timed_out:status,count="timeout",0
            elif code==125 or code==126 or code==127:status,count="unavailable",0
            else:status,count=count_tests(stack,text,code)
            return {"status":status,"tests":count,"exit_code":code,"output":text[-MAX_OUTPUT:],
                    "image":image,"command":" ".join(command),"isolation":"Local Docker, network disabled, read-only staged source, non-root, resource limits",
                    "note":"A test result is evidence about this suite, not proof the application is correct or secure."}
        finally:
            if proc and proc.poll() is None:
                proc.kill()
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:pass
            # Clean only the container name generated by this invocation.
            try:subprocess.run(prefix+["rm","-f",name],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=8)
            except (OSError,subprocess.TimeoutExpired):pass
