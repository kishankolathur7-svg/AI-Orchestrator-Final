"""Local, opt-in Git checkpoints of approved project text files.
Uses Git plumbing, not checkout, hooks, filters, generated scripts or network pushes.
"""
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
from .store import uid,now

class GitCheckpoints:
    def __init__(self,app):
        self.app=app;self.db=app.db
        self.db.run("""CREATE TABLE IF NOT EXISTS git_checkpoints(
            id TEXT PRIMARY KEY,project TEXT NOT NULL,sha TEXT NOT NULL,message TEXT NOT NULL,created TEXT NOT NULL)""")
    def repo(self,project):
        self.app.project(project,False)
        base=self.db.root/"git";base.mkdir(exist_ok=True)
        repo=base/(project+".git")
        if base.is_symlink() or repo.is_symlink():raise ValueError("Git storage symlinks are forbidden.")
        return repo
    def git(self,repo,args,data=None,ok=(0,)):
        binary=shutil.which("git")
        if not binary:raise ValueError("Git is not installed. Install Git for Windows and try again.")
        env={k:v for k,v in os.environ.items() if k.upper() in {"PATH","SYSTEMROOT","WINDIR","TEMP","TMP","HOME","USERPROFILE","PROGRAMFILES","PROGRAMDATA","SYSTEMDRIVE","COMSPEC"}}
        env.update({"GIT_CONFIG_NOSYSTEM":"1","GIT_CONFIG_GLOBAL":os.devnull,"GIT_CONFIG_SYSTEM":os.devnull,
                    "GIT_AUTHOR_NAME":"Nexus Workspace","GIT_AUTHOR_EMAIL":"nexus@localhost",
                    "GIT_COMMITTER_NAME":"Nexus Workspace","GIT_COMMITTER_EMAIL":"nexus@localhost",
                    "GIT_TERMINAL_PROMPT":"0"})
        p=subprocess.run([binary,"-c","core.hooksPath="+os.devnull,"-c","commit.gpgSign=false","--git-dir",str(repo.resolve()),*args],
             input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=25,env=env,shell=False)
        if p.returncode not in ok:raise ValueError("Git checkpoint failed: "+p.stderr.decode(errors="replace")[:1000])
        return p.stdout.strip()
    def checkpoint(self,project,message,confirm):
        if confirm!="COMMIT":raise ValueError("Explicit COMMIT confirmation required.")
        if not isinstance(message,str) or not message.strip() or len(message)>200:raise ValueError("Enter a commit message (max 200 characters).")
        with self.app.write_lock:
            repo=self.repo(project)
            files=self.app.engineering.snapshot(project)
            if not files:raise ValueError("No approved source files to checkpoint.")
            if not repo.exists():self.git(repo,["init","--bare","--template=","--object-format=sha1"])
            tree={}
            for path,content in files.items():
                cur=tree
                parts=path.split("/")
                for part in parts[:-1]:cur=cur.setdefault(part,{})
                cur[parts[-1]]=content
            def make_tree(node):
                records=[]
                for name,value in node.items():
                    if isinstance(value,dict):sha=make_tree(value);kind="tree";mode="040000"
                    else:sha=self.git(repo,["hash-object","-w","--no-filters","--stdin"],value.encode("utf-8"));kind="blob";mode="100644"
                    records.append(f"{mode} {kind} ".encode()+sha+b"\t"+name.encode("utf-8")+b"\0")
                return self.git(repo,["mktree","-z"],b"".join(records))
            sha_tree=make_tree(tree).decode("ascii")
            parent=self.git(repo,["rev-parse","--verify","refs/heads/main"],ok=(0,128)).decode("ascii")
            if parent and not re.fullmatch("[0-9a-f]{40}",parent):raise ValueError("Invalid Git ref.")
            args=["commit-tree",sha_tree,"-m",message.strip()]
            if parent:args+=["-p",parent]
            sha=self.git(repo,args).decode("ascii")
            self.git(repo,["update-ref","refs/heads/main",sha,parent or "0"*40])
            self.git(repo,["symbolic-ref","HEAD","refs/heads/main"])
            self.db.run("INSERT INTO git_checkpoints VALUES(?,?,?,?,?)",(uid(),project,sha,message.strip(),now()))
            self.db.activity("Git","Local checkpoint "+sha[:10])
            return {"sha":sha}
    def list(self,project):
        self.app.project(project,False)
        return self.db.rows("SELECT * FROM git_checkpoints WHERE project=? ORDER BY rowid DESC LIMIT 100",(project,))
    def bundle(self,project):
        repo=self.repo(project)
        if not repo.exists():raise ValueError("Create a Git checkpoint first.")
        with tempfile.TemporaryDirectory() as d:
            dest=pathlib.Path(d)/"nexus-project.bundle"
            self.git(repo,["bundle","create",str(dest),"--all"])
            return dest.read_bytes()
