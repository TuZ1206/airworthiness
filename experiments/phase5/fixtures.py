"""Fixed synthetic records only. Never read project materials, live settings or a user-supplied dataset."""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = json.loads((HERE / "synthetic.json").read_text(encoding="utf-8"))
SOURCES = "source_id title version status review locator text url".split()
NODES = "id title chapter kind source review".split()
EDGES = "id src dst kind source review".split()


def unpack(records, fields):
    rows = [dict(zip(fields, row, strict=True)) for row in records]
    if len({row[fields[0]] for row in rows}) != len(rows):
        raise ValueError("duplicate synthetic ID")
    return rows


def authorized(revoke=()):
    sources = {}
    for row in unpack(DATA["sources"], SOURCES):
        sid = row["source_id"]
        if not sid.startswith("LAB-") or not row["url"].startswith("https://example.invalid/lab/"):
            raise ValueError("only synthetic sources are permitted")
        if (sid not in revoke and row["status"] == "effective" and row["review"] == "approved"
                and row["text"].strip() and row["locator"] and row["version"]):
            row["sha256"] = hashlib.sha256(row["text"].encode("utf-8")).hexdigest()
            sources[sid] = row
    nodes = {n["id"]: n for n in unpack(DATA["nodes"], NODES)
             if n["source"] in sources and n["review"] == "approved"}
    edges = [e for e in unpack(DATA["edges"], EDGES)
             if e["source"] in sources and e["review"] == "approved"
             and e["src"] in nodes and e["dst"] in nodes]
    return sources, list(nodes.values()), edges
