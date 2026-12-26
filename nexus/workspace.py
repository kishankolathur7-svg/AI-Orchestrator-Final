"""Project files are confined to generated internal IDs, no arbitrary root file access."""
import pathlib, hashlib, os, difflib, tempfile
ALLOWED={".py",".js",".mjs",".cjs",".jsx",".ts",".tsx",".html",".css",".json",".md",".txt",".csv",".sql",".yaml",".yml",".toml",".ini",".xml",".svg",".sh",".ps1",".bat",".ipynb",".gitignore",".dockerfile"}
BLOCKED={".env",".git",".ssh","credentials","secrets","node_modules","__pycache__",".venv"}
def linked(path):
    return path.is_symlink() or (hasattr(os.path,"isjunction") and os.path.isjunction(path))
def digest(data): return hashlib.sha256(data).hexdigest()
def target(root,project,path):
    if not isinstance(path,str) or not path or len(path)>240 or "\\" in path or ":" in path or path.startswith("/"): raise ValueError("Use a relative path like src/app.py.")
    parts=path.split("/")
    if any(ord(c)<32 or c in '<>"|?*' for c in path):raise ValueError("Unsupported path characters.")
    if any(not p or p in {".",".."} or p.lower() in BLOCKED or p.lower().startswith((".env","secret","credential")) or p.endswith((" ",".")) for p in parts): raise ValueError("Restricted or invalid path.")
    # Windows reserved device names, including extensions.
    if any(p.split(".")[0].upper() in {"CON","PRN","AUX","NUL",*[f"COM{i}" for i in range(1,10)],*[f"LPT{i}" for i in range(1,10)]} for p in parts): raise ValueError("Reserved filename.")
    if pathlib.Path(path).suffix.lower() not in ALLOWED and pathlib.Path(path).name.lower() not in {"dockerfile","makefile",".gitignore"}: raise ValueError("Only supported project text/source files are allowed.")
    base=pathlib.Path(root)/"projects"/project
    if linked(base) or linked(pathlib.Path(root)/"projects"): raise ValueError("Symlink paths are blocked.")
    base.mkdir(parents=True,exist_ok=True)
    f=base.joinpath(*parts)
    if any(linked(p) for p in [f,*list(f.parents)[:len(parts)]]): raise ValueError("Symlink paths are blocked.")
    if not f.resolve().is_relative_to(base.resolve()): raise ValueError("Path outside project.")
    return f
def read(root,project,path):
    f=target(root,project,path)
    if not f.exists(): return b""
    if not f.is_file() or f.stat().st_size>200_000: raise ValueError("Not a readable text file or file exceeds 200 KB.")
    data=f.read_bytes()
    data.decode("utf-8")
    return data
def list_files(root,project):
    base=pathlib.Path(root)/"projects"/project
    if not base.is_dir() or linked(base) or linked(base.parent): return []
    out=[]
    for folder,dirs,files in os.walk(base,followlinks=False):
        dirs[:]=[d for d in dirs if d.lower() not in BLOCKED and not linked(pathlib.Path(folder)/d)]
        for file in files:
            p=pathlib.Path(folder)/file; rel=p.relative_to(base).as_posix()
            try:
                safe=target(root,project,rel)
                if safe.is_file() and safe.stat().st_size<=200_000:
                    out.append({"path":rel,"size":safe.stat().st_size})
            except (ValueError,OSError): pass
            if len(out)>=300:return sorted(out,key=lambda x:x["path"])
    return sorted(out,key=lambda x:x["path"])
def patch(old,new,path):
    return "".join(difflib.unified_diff(old.splitlines(keepends=True),new.splitlines(keepends=True),fromfile="before/"+path,tofile="after/"+path))
def apply(root,proposal):
    f=target(root,proposal["project"],proposal["path"])
    old=read(root,proposal["project"],proposal["path"])
    if digest(old)!=proposal["old_hash"]: raise ValueError("File changed since proposal. Reject and create a fresh proposal.")
    # Retain the previous bytes, including empty existing files.
    if f.exists():
        backup=pathlib.Path(root)/"backups"/proposal["id"]
        backup.mkdir(parents=True,exist_ok=True)
        (backup/"previous.txt").write_bytes(old)
    f.parent.mkdir(parents=True,exist_ok=True)
    # Atomic replacement; the app never executes generated code.
    fd,temp=tempfile.mkstemp(dir=f.parent,prefix=".nexus-")
    try:
        with os.fdopen(fd,"wb") as fp: fp.write(proposal["content"].encode("utf-8"))
        os.replace(temp,f)
    finally:
        if os.path.exists(temp): os.unlink(temp)
