"""Rebuildable SQLite catalog and literal Chinese substring search."""
import hashlib
import json
import math
import os
import re
import sqlite3
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .ingest import load_inputs
from .glossary_context import add_related_passages, current_glossary
from .chapter_graph import build_chapter_graph
from .identity import build_document_identity
from .knowledge_maps import load_knowledge_maps, load_review_ledger, public_map, reviewed_map, reviewed_node
from .reading import render_document
from .review_evidence import approved_source
from .property_index import CATEGORIES, entity_mappings, load_property_index

PUBLIC_FIELDS = "source_id,title,chapter_id,chapter_title,document_code,document_status,publish_date,url,review_status,content_kind".split(",")
NAVIGATION_NOTE = ("条款、章节定位依据正文的明确编号；PDF 页目录依据提取页码。"
                   "自动阅读分段和普通段落仅用于导航，不代表原文条款。"
                   "术语关键词匹配不等于释义核验；精确引文定位也不代表专业审核通过。")


@contextmanager
def connect(path):
    db = sqlite3.connect(str(path), timeout=15)
    db.execute("PRAGMA temp_store=MEMORY")
    db.row_factory = sqlite3.Row
    try:
        yield db
    finally:
        db.close()


def input_fingerprint(root):
    root = Path(root).resolve()
    paths = [path for folder in ("chapters", "acquired", "verification", "knowledge-maps", "reviews", "property-index")
             for path in sorted((root / "data" / folder).rglob("*"))]
    digest = hashlib.sha256()
    for module in ("catalog.py", "chapter_graph.py", "identity.py", "bindings.py", "extraction_risks.py", "knowledge_maps.py", "review_evidence.py", "ingest.py", "reading.py", "locators.py", "glossary_context.py", "review_workbench.py", "verification.py", "property_index.py"):
        path = Path(__file__).with_name(module)
        digest.update(module.encode())
        digest.update(path.read_bytes() if path.is_file() else b"<not-installed>")
    for path in paths:
        if path.is_file():
            stat = path.stat()
            digest.update(f"{path.relative_to(root)}:{stat.st_size}:{stat.st_mtime_ns}".encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


def build_catalog(root, path):
    root, path = Path(root).resolve(), Path(path).resolve()
    chapters, docs, terms, errors, issues = load_inputs(root)
    review_rows, review_ledger, review_errors = load_review_ledger(root)
    by_source = {doc["source_id"]: doc for doc in docs}
    for doc in docs:
        sid = doc["source_id"]
        if doc["review_status"] == "approved" and not approved_source(sid, review_ledger, by_source):
            doc["review_status"] = "update_required"
            issues.append({"kind": "unverified_approval", "source_id": sid,
                           "message": "审批记录与当前来源、版本或可引用正文不符，已撤下通过标记，需重新审核。"})
    terms = add_related_passages(terms, by_source, review_ledger)
    knowledge_maps, _, knowledge_errors = load_knowledge_maps(root, chapters, docs, review_ledger)
    identity = build_document_identity(docs)
    property_rows = load_property_index(root, docs)
    property_entities = entity_mappings(root, property_rows)
    errors.extend(review_errors)
    errors.extend(knowledge_errors)
    if errors:
        raise ValueError("Data validation failed:\n" + "\n".join(errors))
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix="catalog-", suffix=".sqlite3", dir=path.parent)
    os.close(fd)
    try:
        with connect(temporary) as db:
            db.executescript("""
                CREATE TABLE chapters (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE documents (source_id TEXT PRIMARY KEY, chapter_id TEXT NOT NULL,
                  title TEXT, document_code TEXT, document_status TEXT, content_kind TEXT,
                  search_text TEXT, payload TEXT NOT NULL);
                CREATE INDEX docs_chapter ON documents(chapter_id, source_id);
                CREATE TABLE terms (term_id TEXT PRIMARY KEY, chapter_id TEXT, source_id TEXT, payload TEXT);
                CREATE TABLE property_categories (property_id TEXT PRIMARY KEY, name TEXT NOT NULL, sort_order INTEGER NOT NULL);
                CREATE TABLE property_source_map (source_id TEXT NOT NULL REFERENCES documents(source_id), property_id TEXT NOT NULL REFERENCES property_categories(property_id), sort_order INTEGER NOT NULL, mapping_status TEXT NOT NULL, mapping_note TEXT NOT NULL, PRIMARY KEY(source_id,property_id));
                CREATE INDEX property_source_order ON property_source_map(property_id, sort_order);
                CREATE TABLE property_entity_map (entity_type TEXT NOT NULL, entity_id TEXT NOT NULL, source_id TEXT NOT NULL REFERENCES documents(source_id), property_id TEXT NOT NULL REFERENCES property_categories(property_id), review_status TEXT NOT NULL, PRIMARY KEY(entity_type,entity_id,property_id));
                CREATE INDEX property_entity_order ON property_entity_map(property_id,entity_type,entity_id);
                CREATE TABLE canonical_documents (
                  canonical_id TEXT PRIMARY KEY, canonical_url TEXT NOT NULL,
                  normalized_code TEXT NOT NULL, markdown_sha256 TEXT NOT NULL,
                  title TEXT, document_status TEXT, review_status TEXT, payload TEXT NOT NULL,
                  version_sha256 TEXT NOT NULL, UNIQUE(canonical_url, normalized_code, version_sha256)
                );
                CREATE TABLE chapter_sources (
                  source_id TEXT PRIMARY KEY, chapter_id TEXT NOT NULL,
                  canonical_id TEXT NOT NULL REFERENCES canonical_documents(canonical_id)
                );
                CREATE INDEX chapter_sources_canonical ON chapter_sources(canonical_id);
                CREATE TABLE document_aliases (
                  canonical_id TEXT NOT NULL REFERENCES canonical_documents(canonical_id),
                  alias_type TEXT NOT NULL, alias TEXT NOT NULL, source_id TEXT NOT NULL,
                  PRIMARY KEY(canonical_id, alias_type, alias, source_id)
                );
                CREATE INDEX document_aliases_lookup ON document_aliases(alias);
                CREATE TABLE identity_conflicts (
                  conflict_id INTEGER PRIMARY KEY, conflict_type TEXT NOT NULL, conflict_key TEXT NOT NULL,
                  source_ids TEXT NOT NULL, detail TEXT NOT NULL
                );
                CREATE TABLE knowledge_maps (
                  chapter_id TEXT PRIMARY KEY, review_status TEXT NOT NULL, version TEXT NOT NULL,
                  payload TEXT NOT NULL
                );
                CREATE TABLE knowledge_nodes (
                  knowledge_node_id TEXT PRIMARY KEY, chapter_id TEXT NOT NULL, name TEXT NOT NULL,
                  category TEXT NOT NULL, review_status TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE INDEX knowledge_nodes_name ON knowledge_nodes(name);
                CREATE TABLE knowledge_relations (
                  knowledge_relation_id TEXT PRIMARY KEY, chapter_id TEXT NOT NULL,
                  from_node_id TEXT NOT NULL, relation_type TEXT NOT NULL, to_node_id TEXT NOT NULL,
                  review_status TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE TABLE knowledge_source_refs (
                  entity_type TEXT NOT NULL, entity_id TEXT NOT NULL, source_id TEXT NOT NULL,
                  source_locator TEXT NOT NULL,
                  PRIMARY KEY(entity_type, entity_id, source_id, source_locator)
                );
                CREATE TABLE review_ledger (
                  entity_type TEXT NOT NULL, entity_id TEXT NOT NULL, review_status TEXT NOT NULL,
                  reviewer TEXT, reviewed_at TEXT, basis_source_ids TEXT, comment TEXT,
                  data_version TEXT, line INTEGER NOT NULL,
                  PRIMARY KEY(entity_type, entity_id, line)
                );
                CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE VIRTUAL TABLE search USING fts5(search_text, tokenize='trigram');
            """)
            for chapter in chapters:
                chapter["graph"] = build_chapter_graph(root, chapter, docs)
                chapter["knowledge_map"] = public_map(
                    knowledge_maps.get(chapter["id"]), review_ledger,
                    by_source)
                db.execute("INSERT INTO chapters VALUES (?,?)", (chapter["id"], json.dumps(chapter, ensure_ascii=False)))
            for item in identity["canonical_documents"]:
                db.execute("INSERT INTO canonical_documents VALUES (?,?,?,?,?,?,?,?,?)", (
                    item["canonical_id"], item["canonical_url"], item["normalized_code"],
                    item["markdown_sha256"], item["title"], item["document_status"],
                    item["review_status"], json.dumps(item, ensure_ascii=False), item["version_sha256"]))
            for item in identity["chapter_sources"]:
                db.execute("INSERT INTO chapter_sources VALUES (?,?,?)", (
                    item["source_id"], item["chapter_id"], item["canonical_id"]))
            for item in identity["aliases"]:
                db.execute("INSERT INTO document_aliases VALUES (?,?,?,?)", (
                    item["canonical_id"], item["alias_type"], item["alias"], item["source_id"]))
            for item in identity["conflicts"]:
                db.execute("INSERT INTO identity_conflicts(conflict_type,conflict_key,source_ids,detail) VALUES (?,?,?,?)", (
                    item["conflict_type"], item["conflict_key"], json.dumps(item["source_ids"], ensure_ascii=False), item["detail"]))
            for chapter_id, item in knowledge_maps.items():
                db.execute("INSERT INTO knowledge_maps VALUES (?,?,?,?)", (
                    chapter_id, item["review_status"], item["version"], json.dumps(item, ensure_ascii=False)))
                for node in item["nodes"]:
                    db.execute("INSERT INTO knowledge_nodes VALUES (?,?,?,?,?,?)", (
                        node["knowledge_node_id"], chapter_id, node["name"], node["category"],
                        node["review_status"], json.dumps(node, ensure_ascii=False)))
                    for ref in node["source_refs"]:
                        db.execute("INSERT INTO knowledge_source_refs VALUES (?,?,?,?)", (
                            "knowledge_node", node["knowledge_node_id"], ref["source_id"], ref["source_locator"]))
                for relation in item["relations"]:
                    db.execute("INSERT INTO knowledge_relations VALUES (?,?,?,?,?,?,?)", (
                        relation["knowledge_relation_id"], chapter_id, relation["from_node_id"], relation["type"],
                        relation["to_node_id"], relation["review_status"], json.dumps(relation, ensure_ascii=False)))
                    for ref in relation["source_refs"]:
                        db.execute("INSERT INTO knowledge_source_refs VALUES (?,?,?,?)", (
                            "knowledge_relation", relation["knowledge_relation_id"], ref["source_id"], ref["source_locator"]))
            for line, item in enumerate(review_rows, start=2):
                db.execute("INSERT INTO review_ledger VALUES (?,?,?,?,?,?,?,?,?)", (
                    item["entity_type"], item["entity_id"], item["review_status"], item["reviewer"],
                    item["reviewed_at"], item["basis_source_ids"], item["comment"], item["data_version"],
                    line))
            for doc in docs:
                search_text = re.sub(r"\s+", "", doc["title"] + " " + doc["document_code"] + " " + doc["body"]).lower()
                db.execute("INSERT INTO documents VALUES (?,?,?,?,?,?,?,?)", (doc["source_id"], doc["chapter_id"], doc["title"], doc["document_code"], doc["document_status"], doc["content_kind"], search_text, json.dumps(doc, ensure_ascii=False)))
                rowid = db.execute("SELECT last_insert_rowid()").fetchone()[0]
                db.execute("INSERT INTO search(rowid,search_text) VALUES (?,?)", (rowid, search_text))
            for position, (property_id, name) in enumerate(CATEGORIES, 1):
                db.execute("INSERT INTO property_categories VALUES (?,?,?)", (property_id, name, position))
            for row in property_rows:
                db.execute("INSERT INTO property_source_map VALUES (?,?,?,?,?)", (
                    row["source_id"], row["property_id"], int(row["sort_order"]),
                    row["mapping_status"], row["mapping_note"]))
            db.executemany("INSERT INTO property_entity_map VALUES (?,?,?,?,?)", property_entities)
            for term in terms:
                db.execute("INSERT INTO terms VALUES (?,?,?,?)", (term["term_id"], term["chapter_id"], term["source_id"], json.dumps(term, ensure_ascii=False)))
            for key, value in {"generated_at": datetime.now(timezone.utc).isoformat(), "fingerprint": input_fingerprint(root), "issues": issues, "errors": errors,
                               "identity_conflicts": identity["conflicts"]}.items():
                db.execute("INSERT INTO metadata VALUES (?,?)", (key, json.dumps(value, ensure_ascii=False)))
            db.commit()
        os.replace(temporary, path)
    finally:
        if Path(temporary).exists():
            Path(temporary).unlink()
    return {"errors": errors, "issues": issues, "sources": len(docs), "chapters": len(chapters)}


def ensure_catalog(root, path):
    if Path(path).is_file():
        try:
            with connect(path) as db:
                stored = json.loads(db.execute("SELECT value FROM metadata WHERE key='fingerprint'").fetchone()[0])
            if stored == input_fingerprint(Path(root).resolve()):
                return
        except (sqlite3.Error, TypeError, json.JSONDecodeError):
            pass
    build_catalog(root, path)


def _public(payload, q=""):
    result = {key: payload[key] for key in PUBLIC_FIELDS}
    plain = re.sub(r"\s+", "", re.sub(r"(?m)^#{1,6}\s+", "", payload["body"]))
    needle = re.sub(r"\s+", "", q).lower()
    position = plain.lower().find(needle) if needle else -1
    start = max(0, position - 45) if position >= 0 else 0
    result["snippet"] = ("…" if start else "") + plain[start:start + 180] + ("…" if len(plain) > start + 180 else "")
    return result


def overview(path):
    with connect(path) as db:
        chapters = [json.loads(row[0]) for row in db.execute("SELECT payload FROM chapters ORDER BY id")]
        totals = dict(chapters=len(chapters), sources=0, fulltext=0, extracted=0, excerpt=0, metadata=0)
        for chapter in chapters:
            chapter.pop("graph", None)
            chapter.pop("knowledge_map", None)
            chapter["count"] = 0
            for kind in ("fulltext", "extracted", "excerpt", "metadata"):
                count = db.execute("SELECT count(*) FROM documents WHERE chapter_id=? AND content_kind=?", (chapter["id"], kind)).fetchone()[0]
                chapter[kind + "_count"] = count
                chapter["count"] += count
                totals[kind] += count
            totals["sources"] += chapter["count"]
    return {"chapters": chapters, "totals": totals}


def property_index(path):
    """Return every source once in the editorial property browsing order."""
    with connect(path) as db:
        groups = [dict(property_id=row[0], name=row[1], items=[])
                  for row in db.execute("SELECT property_id,name FROM property_categories ORDER BY sort_order")]
        by_id = {group["property_id"]: group for group in groups}
        for row in db.execute("""
            SELECT m.property_id,m.mapping_status,m.mapping_note,d.payload
            FROM property_source_map m JOIN documents d ON d.source_id=m.source_id
            WHERE m.mapping_status IN ('pending', 'approved')
            ORDER BY (SELECT sort_order FROM property_categories WHERE property_id=m.property_id),
                     m.sort_order,m.source_id
        """):
            item = json.loads(row["payload"])
            by_id[row["property_id"]]["items"].append({
                "source_id": item["source_id"], "title": item["title"],
                "document_code": item["document_code"], "chapter_id": item["chapter_id"],
                "document_status": item["document_status"], "content_kind": item["content_kind"],
                "review_status": item["review_status"], "mapping_status": row["mapping_status"], "mapping_note": row["mapping_note"],
            })
    return groups


def resources(path, q="", chapter="", status="", content_kind="", page=1, page_size=20):
    page_size, page = max(1, min(100, int(page_size))), max(1, int(page))
    clauses, params = [], []
    for key, value in (("chapter_id", chapter), ("document_status", status), ("content_kind", content_kind)):
        if value:
            clauses.append("d." + key + "=?")
            params.append(value)
    needle = re.sub(r"\s+", "", q[:200]).lower()
    order = "d.chapter_id, d.source_id"
    join = ""
    if len(needle) >= 3:
        join = " JOIN search ON search.rowid=d.rowid"
        clauses.append("search MATCH ?")
        params.append('"' + needle.replace('"', '""') + '"')
        order = "bm25(search), " + order
    elif needle:
        clauses.append("instr(d.search_text, ?) > 0")
        params.append(needle)
    order = "CASE d.document_status WHEN 'effective' THEN 0 WHEN 'unknown' THEN 1 ELSE 2 END, " + order
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    with connect(path) as db:
        total = db.execute("SELECT count(*) FROM documents d" + join + where, params).fetchone()[0]
        pages = max(1, math.ceil(total / page_size))
        page = min(page, pages)
        rows = db.execute("SELECT d.payload FROM documents d" + join + where + " ORDER BY " + order + " LIMIT ? OFFSET ?", [*params, page_size, (page - 1) * page_size]).fetchall()
    return {"items": [_public(json.loads(row[0]), q) for row in rows], "total": total, "page": page, "page_size": page_size, "pages": pages}


def chapter(path, chapter_id):
    with connect(path) as db:
        row = db.execute("SELECT payload FROM chapters WHERE id=?", (chapter_id,)).fetchone()
        if not row:
            return None
        result = json.loads(row[0])
        result["knowledge_map"] = reviewed_map(db, chapter_id)
        result["documents"] = [_public(json.loads(x[0])) for x in db.execute("SELECT payload FROM documents WHERE chapter_id=? ORDER BY source_id", (chapter_id,))]
        result["glossary"] = current_glossary(db, [json.loads(x[0]) for x in db.execute(
            "SELECT payload FROM terms WHERE chapter_id=? ORDER BY term_id", (chapter_id,))])
    guide = result.get("guide")
    if guide:
        lines = ["## 本章定位", guide["positioning"], "## 专题路径"]
        for section in guide["sections"]:
            lines.extend([f"### {section['title']}", section["summary"],
                          "关联来源：" + "、".join(ref if isinstance(ref, str) else ref["source_id"] for ref in section["sources"])])
        lines.extend(["## 跨章衔接"])
        lines.extend(f"- {item['chapter_id'].upper()}：{item['reason']}" for item in guide.get("related", []))
        lines.extend(["## 使用提示", "本页仅组织待审核的阅读线索；文件效力、正文可用性和具体条款仍须对照官方来源及专业审核记录。"])
        text = "\n\n".join(lines)
    else:
        text = "## 阅读导引\n\n" + result["description"] + "\n\n本页为资料导航，不构成官方原文或专业结论。选择左侧文件，可在本页阅读现有正文。\n\n## 本章主题\n\n" + "\n".join("- " + x for x in result.get("topics", [])) + "\n\n## 使用提示\n\n先查看文件有效状态与正文可用性，再核对相关段落。所有待审资料均需专业成员复核。"
    result["guide_html"] = render_document(text)[0]
    return result


def knowledge_map(path, chapter_id):
    """Revalidate publication against the current review ledger."""
    with connect(path) as db:
        return reviewed_map(db, chapter_id)


def knowledge_node(path, knowledge_node_id):
    """Expose exactly the evidence allowed by the current publication decision."""
    with connect(path) as db:
        return reviewed_node(db, knowledge_node_id)


def document(path, source_id):
    with connect(path) as db:
        row = db.execute("SELECT payload FROM documents WHERE source_id=?", (source_id,)).fetchone()
        if not row:
            return None
        payload = json.loads(row[0])
        result = {**payload, **_public(payload)}
        result.pop("body")
        result["html"], result["toc"] = render_document(payload["body"], extracted=payload["content_kind"] == "extracted")
        result["navigation_note"] = NAVIGATION_NOTE
        if payload["content_kind"] == "extracted":
            result["extraction_note"] += " 自动阅读分段仅用于导航，不代表原文条款。"
        result["glossary"] = current_glossary(db, [json.loads(x[0]) for x in db.execute(
            "SELECT payload FROM terms WHERE source_id=? ORDER BY term_id", (source_id,))])
        result["related_sources"] = []
        for other in db.execute("SELECT payload FROM documents WHERE source_id<>? ORDER BY source_id", (source_id,)):
            candidate = json.loads(other[0])
            if candidate["url"] == payload["url"]:
                result["related_sources"].append(_public(candidate))
    return result


def quality(path):
    result = overview(path)
    with connect(path) as db:
        for key in ("generated_at", "issues", "errors"):
            result[key] = json.loads(db.execute("SELECT value FROM metadata WHERE key=?", (key,)).fetchone()[0])
        readable, active, unique, risks = 0, 0, set(), set()
        statuses = {"abolished": 0, "unknown": 0, "approved_sources": 0}
        result["extraction_risks"] = []
        result["gaps"] = []
        result["resolved_metadata"] = []
        result["resolved_issues"] = []
        for row in db.execute("SELECT payload FROM documents ORDER BY source_id"):
            doc = json.loads(row[0])
            if doc["document_status"] in ("abolished", "unknown"):
                statuses[doc["document_status"]] += 1
            statuses["approved_sources"] += int(doc["review_status"] == "approved")
            if doc["content_kind"] in {"fulltext", "extracted"}:
                readable += 1
                active += int(doc["document_status"] == "effective")
                body_key = hashlib.sha256(doc["body"].encode()).hexdigest()
                unique.add(body_key)
                if doc.get("extraction_risk"):
                    risks.add(body_key)
                    result["extraction_risks"].append(dict(source_id=doc["source_id"], body_sha256=body_key,
                                                            **doc["extraction_risk"]))
            result["resolved_issues"].extend(doc.get("resolved_issues", []))
            result["resolved_metadata"].extend(
                {**entry, "source_id": doc["source_id"]}
                for entry in doc.get("metadata_verification", []) if isinstance(entry, dict)
                and entry.get("application") in {"corrected", "already_matches", "explained", "confirmed"})
            if doc["content_kind"] in {"metadata", "excerpt"}:
                result["gaps"].append({**_public(doc), "reason": doc["extraction_note"]})
        terms = [json.loads(x[0]) for x in db.execute("SELECT payload FROM terms")]
        result["metrics"] = dict(**statuses, readable=readable, effective_readable=active,
            unique_bodies=len(unique), terms=len(terms), ocr_risks=len(risks),
            term_hits=sum(t["locator_status"] in {"text_match", "verified_clause"} for t in terms),
            related_passages=sum(bool(t.get("related_passage")) for t in terms),
            stale_bindings=sum(i["kind"] == "stale_acquisition" for i in result["issues"]),
            canonical_documents=db.execute("SELECT count(*) FROM canonical_documents").fetchone()[0])
    return result
