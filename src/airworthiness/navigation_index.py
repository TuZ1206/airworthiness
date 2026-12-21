"""Rebuildable local passage index. Never creates, approves or exports evidence."""
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import threading
import unicodedata

from . import catalog, reading, passage_search
from .review_evidence import approved_source, current_documents, current_ledger


def compact(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _eligible(doc, ledger, documents):
    sid = doc["source_id"]
    state = doc["review_status"]
    decision = ledger.get(("source", sid), {}).get("review_status", state)
    return (doc["document_status"] == "effective" and doc["content_kind"] in {"fulltext", "extracted"}
            and not doc.get("evidence_restricted") and bool(doc.get("body", "").strip())
            and ((state == "pending" and decision == "pending") or approved_source(sid, ledger, documents)))


def _passages(body, extracted):
    for loc in reading.document_locations(body, extracted=extracted, page_context=True):
        line = loc["text"].strip()
        if loc["kind"] == "paragraph" and len(compact(line)) < 8:
            continue
        yield (loc["id"], loc["clause"], loc["page"], loc["attachment"], line, compact(line))


def _write_cache(path, fingerprint, texts):
    fd, raw = tempfile.mkstemp(prefix="nav-", suffix=".sqlite3", dir=path.parent)
    os.close(fd)
    try:
        with catalog.connect(raw) as conn:
            conn.executescript("""
            CREATE TABLE version (signature TEXT);
            CREATE TABLE passages (body_key TEXT,anchor TEXT,clause TEXT,page INTEGER,
                                   attachment INTEGER,quote TEXT,normalized TEXT);
            """)
            conn.execute("INSERT INTO version VALUES (?)", (fingerprint,))
            for key, (body, extracted) in texts.items():
                conn.executemany("INSERT INTO passages VALUES (?,?,?,?,?,?,?)",
                                 ((key, *p) for p in _passages(body, extracted)))
            passage_search.install(conn)
            conn.commit()
        os.replace(raw, path)
    finally:
        Path(raw).unlink(missing_ok=True)


def _valid_cache(path, signature):
    if path.is_file():
        try:
            with catalog.connect(path) as conn:
                return conn.execute("SELECT signature FROM version").fetchone()[0] == signature
        except (sqlite3.Error, TypeError):
            pass
    return False


class NavigationIndex:
    """Lazy, process-local snapshot. An atomic catalog rebuild invalidates all routes."""

    def __init__(self, database):
        self.database = Path(database)
        self._lock = threading.Lock()
        self._key = None
        self._snapshot = None

    def load(self):
        with self._lock:
            stat = self.database.stat()
            key = (stat.st_ino, stat.st_mtime_ns, stat.st_size)
            if self._key != key:
                self._snapshot = self._load()
                self._key = key
            return self._snapshot

    def _load(self):
        with catalog.connect(self.database) as db:
            db.execute("BEGIN")
            documents = current_documents(db)
            ledger = current_ledger(db)
            chapters = [json.loads(r[0]) for r in db.execute("SELECT payload FROM chapters ORDER BY id")]
            terms = [json.loads(r[0]) for r in db.execute("SELECT payload FROM terms ORDER BY term_id")]
        texts, candidates = {}, {}
        for sid, doc in sorted(documents.items()):
            if _eligible(doc, ledger, documents):
                key = digest(doc["content_kind"] + "\n" + doc["body"])
                texts[key] = (doc["body"], doc["content_kind"] == "extracted")
                candidates[sid] = key
        path = self.database.with_suffix(".navigation.sqlite3")
        signature = digest(json.dumps(sorted(texts)) + digest(Path(reading.__file__).read_text("utf-8")) +
                           digest(Path(__file__).read_text("utf-8")) + "fts5-v1")
        if not _valid_cache(path, signature):
            _write_cache(path, signature, texts)
        groups = {key: [] for key in texts}
        with catalog.connect(path) as db:
            for row in db.execute("SELECT * FROM passages ORDER BY rowid"):
                groups[row[0]].append(tuple(row[1:]))
        return documents, candidates, groups, chapters, terms
