"""Local review packets. Suggestions and working notes are never approval records."""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from functools import lru_cache
import re
import hashlib
import json
from pathlib import Path

from .ingest import load_inputs
from .reading import document_locations
from .knowledge_maps import load_knowledge_maps, load_review_ledger
from .review_evidence import evidence_refs, location_matches, review_target, source_snapshot

SCHEMA = "review-opinions-v1"
ACTIONS = ("建议采纳", "建议修改", "补充依据", "不予采纳", "撤回意见")
OPINION_FIELDS = ("data_signature", "key", "fingerprint", "action", "reviewer", "reviewed_at", "opinion")
LABELS = {"knowledge_node": "节点", "knowledge_relation": "关系", "knowledge_map": "章图", "source": "来源"}


def data_signature(root: Path) -> str:
    """Content only. Stable across checkouts with identical data, independent of build time."""
    root = Path(root)
    h = hashlib.sha256()
    inputs = [p for folder in ("chapters", "reviews", "knowledge-maps", "verification", "acquired")
              for p in (root / "data" / folder).rglob("*")
              if p.is_file() and p.suffix in {".csv", ".md", ".json"}]
    inputs += [root / "scripts" / p for p in ("workbench_candidates.json", "review_workbench.html",
                                              "build_review_workbench.py")]
    inputs += [root / "src" / "airworthiness" / (m + ".py") for m in
               ("ingest", "bindings", "verification", "reading", "review_evidence",
                "review_workbench", "knowledge_maps", "extraction_risks")]
    for p in sorted(inputs, key=lambda path: path.relative_to(root).as_posix()):
        h.update(p.relative_to(root).as_posix().encode("utf-8") + b"\0")
        h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


def digest(value):
    value = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _entry(target, name, summary, chapter, ledger, history):
    key = target["entity_type"], target["entity_id"]
    latest = ledger.get(key, {})
    current = all(latest.get(k) == v for k, v in target.items())
    return {**target, "chapter": chapter, "name": name, "summary": summary,
            "kind": LABELS[key[0]], "review_status": latest.get("review_status", "未登记"),
            "ledger_match": current, "history": history.get(key, [])}


@lru_cache(maxsize=12)
def _reader_context(body, extracted):
    return document_locations(body, extracted=extracted, page_context=True)


def _place_label(doc, anchor, quote):
    # Use the exact paragraph containing the quote. An article can span several PDF pages.
    if not anchor or not quote:
        return ""
    positions = _reader_context(doc["body"], doc["content_kind"] == "extracted")
    for loc in positions:
        if loc["kind"] != "paragraph" or anchor not in (loc["id"], loc["clause"]) or quote not in loc["text"]:
            continue
        parts = []
        clause = re.fullmatch(r"clause-([0-9]+(?:-[0-9]+[a-z]?)?)", loc["clause"] or "")
        if clause:
            parts.append("第" + clause[1].replace("-", ".").upper() + "条")
        if loc["page"]:
            attachment = f"附件 {loc['attachment']} · " if loc["attachment"] else ""
            parts.append(attachment + f"PDF 第{loc['page']}页")
        elif doc["content_kind"] == "extracted":
            parts.append("段落已定位，页码待核")
        else:
            parts.append("网页正文")
        return " · ".join(parts)
    return ""


def _reference(base, ref, doc, suggestion):
    sid = doc["source_id"]
    key = base["entity_id"] + "@" + sid
    anchor = quote = ""
    status = "待补依据"
    reason = "未找到与本项主张直接相关的段落，请核对原件或更换依据。"
    if ref.get("role") == "navigation":
        status, reason = "仅导航", "受控原件已登记页码，不作为公开引用。"
    elif doc.get("evidence_restricted"):
        status, reason = "识别受限", doc["extraction_note"]
    elif doc["document_status"] != "effective":
        status, reason = "效力待核", "未取得有效状态，不得作为现行依据。"
    elif doc["content_kind"] not in {"fulltext", "extracted"}:
        status, reason = "缺公开正文", "只有标准登记或摘录，请取得可合法使用的原件。不能把状态页作为条文依据。"
    elif ref.get("source_locator") or ref.get("quote"):
        if location_matches(ref, doc):
            status, reason = "已定位", "现有草案的原文短引已逐字匹配。请核实语义、上下文与适用性。"
            anchor, quote = ref["source_locator"], ref["quote"]
        else:
            status, reason = "定位失效", "已登记锚点或短引与正文不符，需重新定位。"
    elif suggestion:
        if suggestion.get("source_locator"):
            if location_matches({**suggestion, "source_id": sid}, doc):
                status = "候选定位"
                anchor, quote = suggestion["source_locator"], suggestion["quote"]
                reason = suggestion.get("note") or ("仅供复核关联主题，须另核关系方向和两端结论。"
                                                     if base["kind"] == "关系" else "核对段落前后文能否支持节点摘要，特别注意适用范围和限制。")
            else:
                status, reason = "定位失效", "候选段落已变化，请重新对照原件。"
        else:
            reason = suggestion.get("note") or reason
    snap = source_snapshot(doc)
    result = {**base, "key": key, "source_id": sid, "title": doc["title"], "code": doc["document_code"],
              "url": doc["url"], "source_status": doc["review_status"], "document_status": doc["document_status"],
              "content_kind": doc["content_kind"], "date": doc.get("publish_date", ""),
              "original_sha256": snap["original_sha256"] or ref.get("original_sha256") or "",
              "body_sha256": snap["body_sha256"], "status": status, "reason": reason,
              "source_locator": anchor, "quote": quote,
              "label": ref.get("label") or (ref.get("source_locator") if status == "仅导航" else _place_label(doc, anchor, quote)),
              "reader": f"/chapters/{doc['chapter_id']}?source={sid}" + (f"#reading-{anchor}" if anchor else "")}
    result["fingerprint"] = digest(result)
    return result


def build_packet(root):
    root = Path(root)
    signature = data_signature(root)
    chapters, docs, _, issues, _ = load_inputs(root)
    documents = {d["source_id"]: d for d in docs}
    rows, ledger, invalid = load_review_ledger(root)
    maps, _, errors = load_knowledge_maps(root, chapters, docs, ledger)
    if issues or invalid or errors:
        raise ValueError("\n".join(issues + invalid + errors))
    hints = json.loads((root / "scripts/workbench_candidates.json").read_text(encoding="utf8"))
    history = defaultdict(list)
    for line, row in enumerate(rows, 2):
        # Reviewer identity and private comments do not belong in a distributable packet.
        history[row["entity_type"], row["entity_id"]].append({
            "line": line, **{f: row[f] for f in ("data_version", "review_status", "reviewed_at", "basis_source_ids")}})
    refs, pilot = [], []
    for chapter, payload in sorted(maps.items()):
        names = {item["knowledge_node_id"]: item["name"] for item in payload["nodes"]}
        targets, sids = [], set()
        for group, kind in (("nodes", "knowledge_node"), ("relations", "knowledge_relation")):
            for entity in payload[group]:
                target = review_target(kind, entity, documents, payload["version"])
                if group == "nodes":
                    name, summary = entity["name"], entity["summary"]
                else:
                    name = names[entity["from_node_id"]] + " → " + names[entity["to_node_id"]]
                    summary = f"审查“{entity['type']}”关系的方向、条件以及两端节点的证据。"
                base = _entry(target, name, summary, chapter, ledger, history)
                base["item_status"] = entity["review_status"]
                targets.append(base)
                sids.update(ref["source_id"] for ref in evidence_refs(entity))
                for ref in entity["source_refs"]:
                    sid = ref["source_id"]
                    hint = hints.get(target["entity_id"] + "@" + sid)
                    refs.append(_reference(base, ref, documents[sid], hint))
        if chapter == "ch01":
            for sid in sorted(sids):
                doc = documents[sid]
                pilot.append({**_entry(review_target("source", doc, documents), doc["title"],
                                       f"{doc['document_code']} · 对照原件核实文号、效力、完整性和使用范围。",
                                       chapter, ledger, history), "item_status": doc["review_status"]})
            pilot.extend(targets)
            pilot.append({**_entry(review_target("knowledge_map", payload, documents), payload["title"],
                                    "核查全章的阅读路径、关系方向和专业适用边界。逐项确认先前的来源、节点、关系意见。",
                                    chapter, ledger, history), "item_status": payload["review_status"]})
    for item in pilot:
        item["key"] = item["entity_type"] + ":" + item["entity_id"]
        kind = item["entity_type"]
        related = [r for r in refs if r["chapter"] == "ch01" and (kind == "knowledge_map"
                   or r["entity_id"] == item["entity_id"] or r["source_id"] == item["entity_id"])]
        item["refs"] = [r["key"] for r in related]
        item["status"] = ("需重核" if not item["ledger_match"] or not related
                          or any(r["status"] not in {"已定位", "仅导航"} for r in related) else "已登记")
        item["fingerprint"] = digest([item, [r["fingerprint"] for r in related]])
    if len({x["key"] for x in refs + pilot}) != len(refs) + len(pilot):
        raise ValueError("重复的审核键，需核对实体和来源标识。")
    if signature != data_signature(root):
        raise ValueError("生成期间输入发生变化，请重新运行。")
    return {"schema": SCHEMA, "data_signature": signature, "pilot": pilot, "references": refs,
            "counts": dict(Counter(r["status"] for r in refs)),
            "chapters": {c["id"]: c["title"] for c in chapters}, "actions": list(ACTIONS)}


def validate_opinions(packet, payload):
    """Verify a portable note history against regenerated data. Never updates the ledger."""
    if not isinstance(payload, dict) or payload.get("schema") != SCHEMA:
        raise ValueError("意见包格式不符")
    if payload.get("data_signature") != packet["data_signature"]:
        raise ValueError("数据版本已变化，请重新打开最新审核包。")
    items = {x["key"]: x for x in packet["pilot"] + packet["references"]}
    events = payload.get("events")
    if not isinstance(events, list) or not events:
        raise ValueError("未找到复核意见")
    fixed = payload.get("sheet_values")
    if fixed is not None and (not isinstance(fixed, list) or len(fixed) != len(events)
                              or any(not isinstance(row, dict) for row in fixed)):
        raise ValueError("审核表行数或字段不完整")
    seen = set()
    for i, event in enumerate(events, 1):
        if not isinstance(event, dict) or set(event) != set(OPINION_FIELDS):
            raise ValueError(f"第 {i} 条意见字段不符")
        if not all(isinstance(event.get(k), str) and event[k].strip() for k in OPINION_FIELDS):
            raise ValueError(f"第 {i} 条意见字段缺失")
        item = items.get(event["key"])
        if (not item or event["data_signature"] != packet["data_signature"]
                or event["fingerprint"] != item["fingerprint"]):
            raise ValueError(f"第 {i} 条对象或指纹已失效")
        if fixed is not None and any(item.get(k) != v for k, v in fixed[i-1].items()):
            raise ValueError(f"第 {i} 条的来源、定位或版本列已被改动")
        if (event["action"] not in ACTIONS or len(event["reviewer"]) > 80 or len(event["opinion"]) > 3000
                or (event["action"] == "建议采纳" and item["status"] not in {"已登记", "候选定位", "已定位"})):
            raise ValueError(f"第 {i} 条意见不符合审核规则")
        when = datetime.fromisoformat(event["reviewed_at"])
        if when.tzinfo is None or when > datetime.now(timezone.utc) or digest(event) in seen:
            raise ValueError(f"第 {i} 条时间无效或意见重复")
        seen.add(digest(event))
    return len(events)


def read_opinions(path):
    if path.suffix.lower() != ".csv":
        return json.loads(path.read_text(encoding="utf-8-sig"))
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not set(OPINION_FIELDS) <= set(reader.fieldnames or ()):
            raise ValueError("CSV 缺少审核意见字段。")
        rows = [row for row in reader if any(row.get(k) for k in OPINION_FIELDS[3:])]
        fields = ("entity_id", "entity_type", "source_id", "source_locator", "quote", "review_status",
                  "basis_source_ids", "data_version", "status", "original_sha256", "body_sha256")
        fixed = [{k: row[k] for k in fields if k in row} for row in rows]
        events = [{k: row[k] for k in OPINION_FIELDS} for row in rows]
    return {"schema": SCHEMA, "data_signature": events[0]["data_signature"] if events else "",
            "events": events, "sheet_values": fixed}
