"""Local, dependency-free code retrieval: BM25-like term weighting + source symbols.
This is lexical/structural retrieval, not neural semantic embeddings.
"""
import ast
import collections
import hashlib
import math
import re

STOP={"the","a","an","and","or","to","of","in","on","with","for","from","is","are","be","this","that","it","as","at","by","we","you","your","build","file","implement","create","return","def","class"}
def terms(text):
    text=re.sub(r"([a-z0-9])([A-Z])",r"\1 \2",text)
    return [t for t in re.findall(r"[a-zA-Z0-9]+",text.lower()) if len(t)>1 and t not in STOP]
def tokens(text):return set(terms(text))

def symbols(path,body):
    found=[]
    if path.lower().endswith(".py"):
        try:
            tree=ast.parse(body)
            for node in ast.walk(tree):
                if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
                    found.append({"name":node.name,"kind":"class" if isinstance(node,ast.ClassDef) else "function","line":node.lineno})
                elif isinstance(node,ast.ImportFrom) and node.module:
                    found.append({"name":node.module,"kind":"import","line":node.lineno})
                elif isinstance(node,ast.Import):
                    for x in node.names:found.append({"name":x.name,"kind":"import","line":node.lineno})
        except (SyntaxError,ValueError,RecursionError):pass
    elif path.lower().endswith((".js",".mjs",".cjs",".ts",".tsx",".jsx")):
        for i,line in enumerate(body.splitlines(),1):
            match=re.search(r"\b(function|class|interface|type)\s+([A-Za-z_$][\w$]*)",line)
            if match:found.append({"name":match[2],"kind":match[1],"line":i})
    return sorted(found,key=lambda x:(x["line"],x["name"]))[:100]

def catalog(files,limit=400):
    """Source map; no imports or generated code execution."""
    out=[]
    for path,content in sorted(files.items()):
        out.append({"path":path,"sha256":hashlib.sha256(content.encode("utf-8")).hexdigest(),"lines":len(content.splitlines()),"symbols":symbols(path,content)[:20]})
        if len(out)>=limit:break
    return out

def search(files,query,limit=6,exclude=()):
    q=tokens(query)
    if not q:return []
    excluded=set(exclude);docs=[]
    for path,body in files.items():
        if path in excluded:continue
        words=collections.Counter(terms(body))
        syms=symbols(path,body)
        docs.append((path,body,words,syms))
    if not docs:return []
    df={t:sum(t in d[2] for d in docs) for t in q}
    idf={t:math.log(1+(len(docs)-df[t]+.5)/(df[t]+.5)) for t in q}
    results=[]
    for path,body,words,syms in docs:
        names=tokens(path)
        symbol_hits=[x for x in syms if q & tokens(x["name"])]
        name_score=sum(idf[t]*4 for t in q & names)
        symbol_score=sum(idf[t]*3 for t in q & set().union(*(tokens(x["name"]) for x in symbol_hits))) if symbol_hits else 0
        lines=body.splitlines() or [""]
        best=None
        for start in range(0,len(lines),14):
            chunk="\n".join(lines[start:start+22])[:1700]
            freq=collections.Counter(terms(chunk));hits=q & freq.keys()
            score=name_score+symbol_score+sum(idf[t]*(freq[t]*2.2/(freq[t]+1.2)) for t in hits)
            # Prefer chunk containing an actual matching declaration.
            in_chunk=[x for x in symbol_hits if start<x["line"]<=start+22]
            if in_chunk:score+=4
            if score and (best is None or score>best["score"]):
                matching=[j for j,line in enumerate(lines[start:start+22]) if q & tokens(line)]
                pos=(in_chunk[0]["line"]-1 if in_chunk else start+(matching[0] if matching else 0))
                left=max(0,pos-3);right=min(len(lines),pos+14)
                best={"path":path,"start_line":left+1,"end_line":right,"snippet":"\n".join(lines[left:right])[:1350],"score":round(score,4),
                     "symbols":[x["name"] for x in in_chunk][:6],"sha256":hashlib.sha256(body.encode("utf-8")).hexdigest()}
        if best:results.append(best)
    return sorted(results,key=lambda r:(-r["score"],r["path"]))[:limit]
