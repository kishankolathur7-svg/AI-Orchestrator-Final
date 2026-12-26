"""Bounded, scope-aware in-process job dispatcher; only independent opted-in cloud work overlaps."""
import queue
import threading

class JobScheduler:
    def __init__(self,capacity,limit):
        self.maxsize=capacity
        self.limit=limit
        self.cv=threading.Condition()
        self.pending=[]
        self.running={}
        self.closed=False
    def qsize(self):
        with self.cv:return len(self.pending)
    def full(self):return self.qsize()>=self.maxsize
    def put_nowait(self,item):
        with self.cv:
            if self.closed or len(self.pending)>=self.maxsize:raise queue.Full
            self.pending.append(item)
            self.cv.notify_all()
    def get(self):
        with self.cv:
            while not self.closed:
                if self.pending:
                    try:limit=max(1,min(4,int(self.limit())))
                    except Exception:limit=1
                    active=list(self.running.values())
                    if len(active)<limit and not any(not j[4] for j in active):
                        for i,item in enumerate(self.pending):
                            job,fn,recover,scope,parallel=item
                            # A local/unscoped job is an exclusive barrier. Don't starve it.
                            if not parallel:
                                if i==0 and not active:
                                    self.running[job]=self.pending.pop(i)
                                    return item
                                break
                            if any(j[3]==scope for j in active):continue
                            self.running[job]=self.pending.pop(i)
                            return item
                # Active work completes via notify; also recheck live concurrency settings.
                self.cv.wait(timeout=.5 if self.pending else None)
            return None
    def task_done(self,id):
        with self.cv:
            self.running.pop(id,None)
            self.cv.notify_all()
    def join(self):
        with self.cv:
            while self.pending or self.running:self.cv.wait()
    def close(self):
        with self.cv:
            self.closed=True;self.cv.notify_all()
    def notify(self):
        with self.cv:self.cv.notify_all()
    def snapshot(self):
        with self.cv:
            return {"running":[{"job":j[0],"scope":j[3]} for j in self.running.values()],
                    "waiting":[{"job":j[0],"scope":j[3]} for j in self.pending]}
