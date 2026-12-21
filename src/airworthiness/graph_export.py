"""Offline graph export with the same evidence rules as the reader and QA context."""
from __future__ import annotations

import json
from collections import defaultdict

from .catalog import connect
from .identity import build_document_identity
from .knowledge_maps import reviewed_map
from .review_evidence import approved, approved_source, current_documents, current_ledger, location_matches


def _canonical(db, documents, eligible):
    """Do not inherit one exemplar's approval for every member of a merged document."""
    groups = defaultdict(set)
    for row in db.execute("SELECT canonical_id, source_id FROM chapter_sources"):
        groups[row["canonical_id"]].add(row["source_id"])
    # Recompute using the active version policy and reject inconsistent catalog rows.
    identity = build_document_identity([doc.copy() for doc in documents.values()])
    expected = {item["canonical_id"]: item for item in identity["canonical_documents"]}
    members = defaultdict(set)
    for link in identity["chapter_sources"]:
        members[link["canonical_id"]].add(link["source_id"])
    output = []
    for row in db.execute("""SELECT canonical_id,payload FROM canonical_documents
                             WHERE review_status='approved' AND document_status='effective'
                             ORDER BY canonical_id"""):
        key = row["canonical_id"]
        item = json.loads(row["payload"])
        if (groups[key] and groups[key] == members[key] and groups[key] <= eligible
                and item == expected.get(key) and item.get("document_status") == "effective"
                and item.get("review_status") == "approved"):
            output.append(item)
    return output


def _index_item(kind, item, eligible, ledger, documents):
    """Legacy prose summaries are navigation only. Formal rows use 'anchor|verbatim quote'."""
    sid = item.get("source_id")
    if sid not in eligible or not approved(kind, item, ledger, documents):
        return False
    raw = item.get("source_locator" if kind == "source_node" else "evidence", "")
    anchor, _, quote = raw.partition("|")
    return location_matches({"source_id": sid, "source_locator": anchor, "quote": quote}, documents[sid])


def approved_graph_payload(database):
    """Produce five separate graph collections without trusting cached public map JSON."""
    source_nodes, source_relations, knowledge_nodes, knowledge_relations = [], [], [], []
    with connect(database) as db:
        db.execute("BEGIN")
        documents, ledger = current_documents(db), current_ledger(db)
        eligible = {sid for sid in documents if approved_source(sid, ledger, documents)}
        canonical = _canonical(db, documents, eligible)
        for row in db.execute("SELECT id,payload FROM chapters ORDER BY id"):
            graph = json.loads(row["payload"]).get("graph") or {}
            node_ids = set()
            for node in graph.get("nodes", []):
                if _index_item("source_node", node, eligible, ledger, documents):
                    source_nodes.append({**node, "label": "SourceIndexNode"})
                    node_ids.add(node["node_id"])
            for edge in graph.get("relations", []):
                if (edge.get("from_node_id") in node_ids and edge.get("to_node_id") in node_ids
                        and _index_item("source_relation", edge, eligible, ledger, documents)):
                    source_relations.append({**edge, "namespace": "source_index"})
            knowledge = reviewed_map(db, row["id"], ledger=ledger, documents=documents)
            if knowledge.get("available"):
                knowledge_nodes.extend({**node, "label": "ChapterKnowledgeNode"} for node in knowledge["nodes"])
                knowledge_relations.extend({**edge, "namespace": "chapter_knowledge"}
                                           for edge in knowledge["relations"])
    return {"canonical_documents": canonical, "source_index_nodes": source_nodes,
            "source_index_relations": source_relations, "knowledge_nodes": knowledge_nodes,
            "knowledge_relations": knowledge_relations}
