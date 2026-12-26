"""Deterministic task graph: ordering, cycle checks, and bounded ready waves."""
MAX_STEPS=48

def topo(steps):
    if not isinstance(steps,list) or not 1<=len(steps)<=MAX_STEPS:
        raise ValueError(f"Plan must contain 1–{MAX_STEPS} steps.")
    ids=[x["id"] for x in steps]
    known=set(ids)
    if len(known)!=len(ids):raise ValueError("Duplicate task identifier.")
    for x in steps:
        deps=x["depends"]
        if len(set(deps))!=len(deps) or x["id"] in deps or not set(deps)<=known:
            raise ValueError("Task dependencies must reference distinct other task IDs.")
    result=[];done=set()
    while len(result)<len(steps):
        ready=[x for x in steps if x["id"] not in done and set(x["depends"])<=done]
        if not ready:raise ValueError("Task graph contains a dependency cycle.")
        for x in ready:result.append(x);done.add(x["id"])
    return result

def ready_wave(rows,limit):
    import json
    done={x["step"] for x in rows if x["status"]=="done"}
    return [x for x in rows if x["status"]!="done" and x["attempts"]<5 and set(json.loads(x["depends"]))<=done][:limit]
