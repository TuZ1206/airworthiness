"""Inspect the first chapter's evidence and prepare unsigned review rows on stdout."""
import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from airworthiness.ingest import load_inputs
from airworthiness.knowledge_maps import REVIEW_FIELDS, load_knowledge_maps, load_review_ledger
from airworthiness.review_evidence import evidence_refs, location_matches, review_target


def inspect(chapter_id):
    chapters, documents, _, errors, _ = load_inputs(ROOT)
    docs = {doc["source_id"]: doc for doc in documents}
    _, ledger, review_errors = load_review_ledger(ROOT)
    maps, _, map_errors = load_knowledge_maps(ROOT, chapters, documents, ledger)
    if errors or review_errors or map_errors:
        raise ValueError("\n".join(errors + review_errors + map_errors))
    payload = maps[chapter_id]
    candidates = []
    positions = []
    for key, kind in (("nodes", "knowledge_node"), ("relations", "knowledge_relation")):
        for item in payload[key]:
            target = review_target(kind, item, docs, payload["version"])
            candidates.append(target)
            for ref in item["source_refs"]:
                sid = ref["source_id"]
                if ref.get("role") == "navigation":
                    status = "仅导航"
                elif location_matches(ref, docs[sid]):
                    status = "正文匹配"
                else:
                    status = "定位失败"
                positions.append((target["entity_id"], sid, status, ref.get("label") or ref["source_locator"]))
    source_ids = {ref["source_id"] for item in payload["nodes"] + payload["relations"] for ref in evidence_refs(item)}
    targets = [review_target("source", docs[sid], docs) for sid in sorted(source_ids)]
    targets.extend(candidates)
    targets.append(review_target("knowledge_map", payload, docs))
    return targets, positions, ledger


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("chapter", nargs="?", default="ch01", choices=[f"ch{i:02}" for i in range(1, 10)])
    parser.add_argument("--candidate-rows", action="store_true", help="输出待审 CSV 至标准输出，不更改台账")
    args = parser.parse_args()
    targets, positions, ledger = inspect(args.chapter)
    unresolved = any(row[2] == "定位失败" for row in positions)
    if args.candidate_rows:
        if unresolved:
            raise SystemExit("存在无法在当前正文定位的依据，不能生成待审行。")
        writer = csv.DictWriter(sys.stdout, fieldnames=REVIEW_FIELDS, lineterminator="\n")
        writer.writeheader()
        for target in targets:
            writer.writerow({**target, "review_status": "pending", "comment": "待专业审核"})
        return
    for row in positions:
        print(*row, sep="  ")
    stale = []
    for target in targets:
        entry = ledger.get((target["entity_type"], target["entity_id"]), {})
        if not all(entry.get(k) == value for k, value in target.items()):
            stale.append(target["entity_id"])
    print(f"共 {len(positions)} 处定位，{len(targets)} 项审核对象。文本匹配不等于专业批准。")
    if stale:
        print("需登记或更新依据", "、".join(stale))
    if stale or unresolved:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
