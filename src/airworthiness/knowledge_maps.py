"""Human-authored chapter knowledge maps, separate from source relation CSVs."""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from .review_evidence import (approved, approved_source, complete_approval, current_documents,
                              current_ledger, evidence_refs, location_matches, source_snapshot)


STATUSES = {"pending", "approved", "rejected", "update_required"}
RELATION_TYPES = {"组成", "前提", "流程", "验证", "约束", "输出", "衔接"}
REVIEW_FIELDS = ["entity_type", "entity_id", "review_status", "reviewer", "reviewed_at",
                 "basis_source_ids", "comment", "data_version"]


def _csv_rows(path: Path):
    if not path.is_file():
        return []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != REVIEW_FIELDS:
            raise ValueError("review-ledger.csv 表头不符合约定")
        return list(reader)


def load_review_ledger(root: Path):
    rows = _csv_rows(Path(root) / "data" / "reviews" / "review-ledger.csv")
    errors = []
    latest = {}
    for index, row in enumerate(rows, start=2):
        if None in row or any(value is None for value in row.values()):
            errors.append(f"review-ledger.csv:{index}: invalid row")
            continue
        if not row["entity_type"].strip() or not row["entity_id"].strip():
            errors.append(f"review-ledger.csv:{index}: entity required")
            continue
        # An invalid last row must never leave the previous approval in effect.
        latest[(row["entity_type"], row["entity_id"])] = {**row, "line": index}
        if row["review_status"] not in STATUSES | {"revoked"}:
            errors.append(f"review-ledger.csv:{index}: invalid status")
        if row["review_status"] == "approved" and not complete_approval(row):
            errors.append(f"review-ledger.csv:{index}: approved record needs reviewer, timestamp, basis and fingerprint")
    if errors:
        latest.clear()
    return rows, latest, errors


def _refs(value, source_ids, chapter_id, errors, label):
    if not isinstance(value, list) or not value:
        errors.append(f"{label}: source_refs required")
        return []
    result = []
    for ref in value:
        if not isinstance(ref, dict) or ref.get("source_id") not in source_ids:
            errors.append(f"{label}: invalid source reference")
            continue
        if not ref["source_id"].startswith(chapter_id.upper() + "-"):
            errors.append(f"{label}: cross-chapter source reference")
            continue
        locator = ref.get("source_locator", "")
        if not isinstance(locator, str):
            errors.append(f"{label}: invalid source locator")
            continue
        role = ref.get("role", "evidence")
        quote = ref.get("quote", "")
        if role not in {"navigation", "evidence"} or not isinstance(quote, str):
            errors.append(f"{label}: invalid evidence role or quote")
            continue
        if role == "navigation" and quote:
            errors.append(f"{label}: navigation cannot contain quotations")
            continue
        result.append({**ref, "source_locator": locator.strip()})
    return result


def load_knowledge_maps(root: Path, chapters: list[dict], documents: list[dict], ledger=None):
    """Load drafts and validate them without altering the fixed chapter CSVs."""
    root = Path(root)
    by_chapter = {chapter["id"]: chapter for chapter in chapters}
    if ledger is None:
        _, ledger, errors = load_review_ledger(root)
    else:
        errors = []
    maps = {}
    folder = root / "data" / "knowledge-maps"
    # Small offline fixtures and older checked-out datasets remain readable;
    # the real repository carries one explicit draft file per chapter.
    if not folder.is_dir():
        return maps, ledger, errors
    for chapter_id in by_chapter:
        path = folder / f"{chapter_id}.json"
        if not path.is_file():
            errors.append(f"{chapter_id}: knowledge map missing")
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            errors.append(f"{chapter_id}: knowledge map is invalid JSON")
            continue
        if (not isinstance(payload, dict) or payload.get("chapter_id") != chapter_id
                or not isinstance(payload.get("version"), str) or not payload["version"].strip()
                or not isinstance(payload.get("nodes"), list) or not isinstance(payload.get("relations"), list)):
            errors.append(f"{chapter_id}: invalid knowledge map identity")
            continue
        if payload.get("review_status") not in STATUSES:
            errors.append(f"{chapter_id}: invalid knowledge map status")
        source_ids = {doc["source_id"] for doc in documents if doc["chapter_id"] == chapter_id}
        nodes, node_ids = [], set()
        for node in payload.get("nodes", []):
            node_id = node.get("knowledge_node_id", "")
            if (not re.fullmatch(r"KM-CH\d{2}-N\d{3}", node_id) or not node_id.startswith("KM-" + chapter_id.upper())
                    or node_id in node_ids):
                errors.append(f"{chapter_id}: invalid knowledge node ID {node_id}")
                continue
            node_ids.add(node_id)
            if node.get("review_status") not in STATUSES or not all(isinstance(node.get(key), str) and node[key].strip()
                                                                       for key in ("name", "category", "summary")):
                errors.append(f"{node_id}: incomplete knowledge node")
                continue
            refs = _refs(node.get("source_refs"), source_ids, chapter_id, errors, node_id)
            nodes.append({**node, "source_refs": refs})
        relations, relation_ids = [], set()
        for relation in payload.get("relations", []):
            relation_id = relation.get("knowledge_relation_id", "")
            if (not re.fullmatch(r"KM-CH\d{2}-R\d{3}", relation_id) or not relation_id.startswith("KM-" + chapter_id.upper())
                    or relation_id in relation_ids or relation.get("from_node_id") not in node_ids
                    or relation.get("to_node_id") not in node_ids or relation.get("type") not in RELATION_TYPES
                    or relation.get("review_status") not in STATUSES):
                errors.append(f"{chapter_id}: invalid knowledge relation {relation_id}")
                continue
            relation_ids.add(relation_id)
            refs = _refs(relation.get("source_refs"), source_ids, chapter_id, errors, relation_id)
            relations.append({**relation, "source_refs": refs})
        maps[chapter_id] = {**payload, "nodes": nodes, "relations": relations}
    return maps, ledger, errors


def _public_entity(item, kind, version, ledger, documents):
    refs = evidence_refs(item)
    if not refs or not approved(kind, item, ledger, documents, version):
        return None
    checked = []
    for ref in refs:
        sid = ref["source_id"]
        doc = documents.get(sid)
        if not approved_source(sid, ledger, documents) or not location_matches(ref, doc):
            return None
        snapshot = source_snapshot(doc)
        checked.append({**ref, "canonical_id": doc.get("canonical_id", ""),
                        "document_code": doc["document_code"], "url": doc["url"],
                        "original_sha256": snapshot["original_sha256"],
                        "body_sha256": snapshot["body_sha256"]})
    return {**item, "source_refs": checked}


def _unpublished(chapter_id):
    return {"chapter_id": chapter_id, "available": False, "message": "章节知识导图暂未发布。"}


def public_map(payload: dict | None, ledger: dict, documents: dict):
    """Require current approvals for the map, each entity and each cited source."""
    if (not payload or not payload.get("version") or not isinstance(payload.get("nodes"), list)
            or not isinstance(payload.get("relations"), list) or not approved("knowledge_map", payload, ledger, documents)):
        return _unpublished(payload.get("chapter_id") if payload else "")
    version = payload["version"]
    nodes = []
    for node in payload["nodes"]:
        visible = _public_entity(node, "knowledge_node", version, ledger, documents)
        if visible:
            nodes.append(visible)
    if not nodes:
        return _unpublished(payload["chapter_id"])
    node_ids = {node["knowledge_node_id"] for node in nodes}
    relations = []
    for edge in payload["relations"]:
        if edge["from_node_id"] in node_ids and edge["to_node_id"] in node_ids:
            visible = _public_entity(edge, "knowledge_relation", version, ledger, documents)
            if visible:
                relations.append(visible)
    return {"chapter_id": payload["chapter_id"], "title": payload.get("title", "章节知识导图"),
            "version": version, "available": True, "nodes": nodes, "relations": relations}


def _context(visible, node_id):
    if not visible or not visible.get("available"):
        return None
    node = next((item for item in visible["nodes"] if item["knowledge_node_id"] == node_id), None)
    if not node:
        return None
    related = [edge for edge in visible["relations"] if node_id in (edge["from_node_id"], edge["to_node_id"])]
    return {"node": node, "relations": related, "question_context": {
        "chapter_id": visible["chapter_id"], "knowledge_node_id": node_id, "name": node["name"],
        "allowed_sources": node["source_refs"]
    }}


def node_context(payload: dict | None, node_id: str, ledger: dict, documents: dict):
    return _context(public_map(payload, ledger, documents), node_id)


def reviewed_map(db, chapter_id, *, ledger=None, documents=None):
    """Re-evaluate current ledger and source data, ignoring the cached public snapshot."""
    row = db.execute("SELECT * FROM knowledge_maps WHERE chapter_id=?", (chapter_id,)).fetchone()
    if not row:
        if not db.execute("SELECT 1 FROM chapters WHERE id=?", (chapter_id,)).fetchone():
            return None
        return _unpublished(chapter_id)
    if row["review_status"] != "approved":
        return _unpublished(chapter_id)
    payload = json.loads(row["payload"])
    if payload.get("chapter_id") != chapter_id or row["version"] != payload.get("version"):
        return _unpublished(chapter_id)
    # Reject inconsistent normalized rows, e.g. a withdrawn node in an old chapter snapshot.
    for key, table, field in (("nodes", "knowledge_nodes", "knowledge_node_id"),
                              ("relations", "knowledge_relations", "knowledge_relation_id")):
        rows = db.execute(f"SELECT * FROM {table} WHERE chapter_id=?", (chapter_id,))
        normalized = {item[field]: item for item in rows}
        for entity in payload[key]:
            stored = normalized.get(entity[field])
            if (not stored or stored["review_status"] != entity["review_status"]
                    or json.loads(stored["payload"]) != entity):
                return _unpublished(chapter_id)
    for collection, kind, field in (("nodes", "knowledge_node", "knowledge_node_id"),
                                    ("relations", "knowledge_relation", "knowledge_relation_id")):
        for entity in payload[collection]:
            recorded = db.execute("SELECT source_id,source_locator FROM knowledge_source_refs "
                                  "WHERE entity_type=? AND entity_id=?", (kind, entity[field]))
            if {tuple(row) for row in recorded} != {(ref["source_id"], ref["source_locator"])
                                                    for ref in entity["source_refs"]}:
                return _unpublished(chapter_id)
    if ledger is None:
        ledger = current_ledger(db)
    if documents is None:
        documents = current_documents(db, chapter_id)
    return public_map(payload, ledger, documents)


def reviewed_node(db, node_id):
    row = db.execute("SELECT chapter_id FROM knowledge_nodes WHERE knowledge_node_id=?", (node_id,)).fetchone()
    return _context(reviewed_map(db, row["chapter_id"]), node_id) if row else None
