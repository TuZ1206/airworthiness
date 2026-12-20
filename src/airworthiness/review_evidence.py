"""Shared, fail-closed review checks for the reader, graph export and QA context."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from functools import lru_cache

from .reading import document_locations


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def source_snapshot(doc):
    """Bind both the registration and the actual readable file, including archive members."""
    provenance = doc.get("body_provenance") or {}
    fields = ("source_id", "chapter_id", "title", "document_code", "publish_date",
              "document_status", "content_kind", "url", "sha256")
    return {**{key: doc.get(key) for key in fields},
            "body_sha256": hashlib.sha256(doc.get("body", "").encode()).hexdigest(),
            "original_sha256": provenance.get("original_sha256") or provenance.get("pdf_sha256"),
            "markdown_sha256": provenance.get("markdown_sha256"),
            "provenance": {key: provenance.get(key) for key in (
                "source_id", "url", "pdf_url", "archive_member", "archive_member_sha256", "originals")}}


def _content(item):
    # Signing one entity must not implicitly sign its children. Their workflow
    # statuses may change independently, but any content change needs a new review.
    if isinstance(item, dict):
        return {key: _content(value) for key, value in item.items() if key != "review_status"}
    if isinstance(item, list):
        return [_content(value) for value in item]
    return item


def evidence_refs(item):
    return [ref for ref in item.get("source_refs", []) if ref.get("role", "evidence") == "evidence"]


def review_target(kind, item, documents, version=""):
    """Return deterministic ledger fields for a reviewer. Never creates an approval."""
    id_key = {"source": "source_id", "knowledge_map": "chapter_id",
              "knowledge_node": "knowledge_node_id", "knowledge_relation": "knowledge_relation_id",
              "source_node": "node_id", "source_relation": "relation_id"}[kind]
    if kind == "knowledge_map":
        version = item["version"]
        refs = [ref for entity in item["nodes"] + item["relations"] for ref in evidence_refs(entity)]
    elif kind in {"knowledge_node", "knowledge_relation"}:
        refs = evidence_refs(item)
    else:
        refs = [item]
        version = documents.get(item["source_id"], {}).get("document_code", "")
    ids = sorted({ref["source_id"] for ref in refs})
    snapshots = [source_snapshot(documents.get(sid, {})) for sid in ids]
    value = [kind, item[id_key], version, _content(item) if kind != "source" else None, snapshots]
    return {"entity_type": kind, "entity_id": item[id_key], "basis_source_ids": ";".join(ids),
            "data_version": f"{version}@sha256:{_digest(value)}"}


def complete_approval(record):
    if not record or record.get("review_status") != "approved":
        return False
    fields = ("reviewer", "reviewed_at", "basis_source_ids", "data_version")
    if not all(isinstance(record.get(k), str) and record[k].strip() for k in fields):
        return False
    try:
        when = datetime.fromisoformat(record["reviewed_at"])
    except ValueError:
        return False
    return (when.tzinfo is not None and when <= datetime.now(timezone.utc)
            and bool(re.fullmatch(r".+@sha256:[0-9a-f]{64}", record["data_version"])))


def approved(kind, item, ledger, documents, version=""):
    if item.get("review_status") != "approved":
        return False
    target = review_target(kind, item, documents, version)
    record = ledger.get((kind, target["entity_id"]))
    return complete_approval(record) and all(record.get(key) == val for key, val in target.items())


def approved_source(source_id, ledger, documents):
    doc = documents.get(source_id)
    if (not doc or doc.get("evidence_restricted") or doc.get("source_id") != source_id
            or doc.get("document_status") != "effective"
            or doc.get("content_kind") not in {"fulltext", "extracted"} or not doc.get("body", "").strip()
            or not doc.get("document_code") or not doc.get("url")):
        return False
    snapshot = source_snapshot(doc)
    return (all(re.fullmatch(r"[0-9a-f]{64}", snapshot[field] or "")
                for field in ("sha256", "markdown_sha256", "original_sha256"))
            and approved("source", doc, ledger, documents))


@lru_cache(maxsize=12)
def _locations(body, extracted):
    return document_locations(body, extracted=extracted)


def location_matches(ref, doc):
    """Match an exact prose run at a real reader anchor, never a TOC or a heading alone."""
    anchor = ref.get("source_locator")
    quote = ref.get("quote")
    if (doc.get("evidence_restricted") or doc.get("source_id") != ref.get("source_id")
            or doc.get("document_status") != "effective"
            or doc.get("content_kind") not in {"fulltext", "extracted"}
            or not isinstance(anchor, str) or not anchor or not isinstance(quote, str)
            or len("".join(quote.split())) < 8 or not doc.get("body")):
        return False
    locations = _locations(doc["body"], doc["content_kind"] == "extracted")
    return sum(loc["text"].count(quote) for loc in locations if loc["kind"] == "paragraph"
               and anchor in (loc["id"], loc["clause"])) == 1


def current_ledger(db):
    # Row order is authoritative. A pending/rejected/update_required row revokes
    # a prior grant even when it has no reviewer or date.
    return {(row["entity_type"], row["entity_id"]): dict(row)
            for row in db.execute("SELECT * FROM review_ledger ORDER BY line")}


def current_documents(db, chapter_id=None):
    fields = ("source_id", "chapter_id", "title", "document_code", "document_status", "content_kind")
    query = "SELECT " + ",".join(fields) + ", payload FROM documents"
    rows = db.execute(query + " WHERE chapter_id=?", (chapter_id,)) if chapter_id else db.execute(query)
    documents = {}
    for row in rows:
        doc = json.loads(row["payload"])
        if all(doc.get(field) == row[field] for field in fields):
            documents[row["source_id"]] = doc
    return documents
