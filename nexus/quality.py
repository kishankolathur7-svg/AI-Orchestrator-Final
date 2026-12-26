"""Transparent source heuristics; never a certification or runtime security scan."""
import re

RULES=[
    ("critical","possible private key","-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----"),
    ("high","possible embedded API credential",r"""(?im)\b(?:api[_-]?key|client[_-]?secret|access[_-]?token)\s*[:=]\s*["'][A-Za-z0-9_./+\-=]{16,}["']"""),
    ("high","shell execution enabled",r"\bshell\s*=\s*True\b"),
    ("high","dynamic code evaluation",r"\b(?:eval|exec)\s*\("),
    ("high","disabled TLS verification",r"\bverify\s*=\s*False\b|rejectUnauthorized\s*:\s*false"),
    ("medium","debug mode enabled",r"\bdebug\s*=\s*True\b"),
    ("medium","potential unsafe deserialization",r"\b(?:pickle\.loads?|yaml\.load)\s*\("),
    ("medium","potential DOM injection",r"\.innerHTML\s*="),
]
def scan(files):
    findings=[]
    # Scan by severity across all files, so an earlier noisy file cannot conceal high risk.
    for severity,label,pattern in RULES:
        for path,source in sorted(files.items()):
            if not path.lower().endswith((".py",".js",".mjs",".cjs",".ts",".tsx",".jsx",".html",".json",".yaml",".yml",".toml",".ini",".sh",".ps1")):continue
            for m in re.finditer(pattern,source):
                findings.append({"path":path,"line":source.count("\n",0,m.start())+1,"severity":severity,"finding":label})
                if len(findings)>=100:return findings
    return findings

def is_test(path):
    p=path.lower()
    return p.startswith(("tests/","test/")) or "/tests/" in p or "/test/" in p or p.split("/")[-1].startswith("test_") or bool(re.search(r'\.(test|spec)\.[^.]+$',p))
