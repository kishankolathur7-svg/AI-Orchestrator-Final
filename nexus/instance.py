"""Prevent a second process from treating an active database as an interrupted run."""
import os,pathlib
class InstanceLock:
    def __init__(self,root):
        root=pathlib.Path(root);root.mkdir(parents=True,exist_ok=True)
        self.file=open(root/".nexus.lock","a+b")
        self.file.seek(0,2)
        if self.file.tell()==0:self.file.write(b"0");self.file.flush()
        self.file.seek(0)
        try:
            if os.name=="nt":
                import msvcrt
                msvcrt.locking(self.file.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(self.file.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            self.file.close();raise ValueError("This Nexus data directory is already open. Close the previous server first.") from None
    def close(self):
        if self.file.closed:return
        try:
            if os.name=="nt":
                import msvcrt
                self.file.seek(0);msvcrt.locking(self.file.fileno(),msvcrt.LK_UNLCK,1)
            else:
                import fcntl
                fcntl.flock(self.file.fileno(),fcntl.LOCK_UN)
        finally:self.file.close()
