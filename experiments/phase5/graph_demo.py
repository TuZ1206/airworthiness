"""Build a portable, offline comparison from a completed two-engine experiment."""
import argparse
import json
from pathlib import Path
from .fixtures import DATA, HERE, authorized


def build(folder):
    result = json.loads((folder / "graph-comparison.json").read_text(encoding="utf-8"))
    _, nodes, edges = authorized()
    _, remaining, links = authorized(["LAB-A"])
    for engine in ["sqlite", "neo4j"]:
        rows = result[engine]["results"]
        if len(rows) != len(DATA["queries"]):
            raise ValueError("missing query results")
        for row, (key, _, _, expected, after) in zip(rows, DATA["queries"], strict=True):
            if (row["key"] != key or row["actual"] != sorted(expected)
                    or row["after_withdrawal"] != sorted(after)):
                raise ValueError("comparison file is not consistent with the fixture")
    result.update(nodes=nodes, edges=edges, remaining=[x["id"] for x in remaining + links])
    data = json.dumps(result, ensure_ascii=False).replace("<", "\\u003c")
    template = (HERE / "comparison.html").read_text(encoding="utf-8")
    (folder / "graph-demo.html").write_text(template.replace("__LAB_DATA__", data), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    build(parser.parse_args().output)
