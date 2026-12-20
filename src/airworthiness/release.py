"""Check library coverage against named, version-controlled registrations."""
import argparse
import gzip
import hashlib
from collections import Counter
import json
from pathlib import Path

from .catalog import connect, quality
from .public_pdfs import publication_candidates


def regressions(report, baseline, readable, located):
    failures = []
    for key in ("sources", "chapters", "terms", "effective_readable"):
        actual = (report["totals"] if key in {"sources", "chapters"} else report["metrics"])[key]
        if actual < baseline[key]:
            failures.append(f"{key}: {actual} < {baseline[key]}")
    for key, values in (("readable_ids", readable), ("located_terms", located)):
        missing = sorted(set(baseline[key]) - set(values))
        if missing:
            failures.append(f"{key}: " + ", ".join(missing))
    failures.extend(f"{issue['source_id']}: {issue['kind']}" for issue in report["issues"]
                    if issue["kind"] in {"stale_acquisition", "unverified_approval"})
    return failures + list(report["errors"])


def check_catalog(root, database, report=None):
    baseline_path = Path(root) / "data/verification/quality-baseline.json"
    if not baseline_path.is_file():
        return ["Missing coverage baseline"]
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    with connect(database) as db:
        readable = [r[0] for r in db.execute(
            "SELECT source_id FROM documents WHERE content_kind IN ('fulltext', 'extracted')")]
        located = [r[0] for r in db.execute("SELECT term_id,payload FROM terms")
                   if json.loads(r[1])["locator_status"] in {"text_match", "verified_clause"}]
    return regressions(report or quality(database), baseline, readable, located)


def check_site(site, report):
    site = Path(site)
    if not (site / "quality/index.html").is_file():
        raise ValueError("Missing quality page")
    data = site / "data"
    snapshot = json.loads((data / "quality.json").read_text(encoding="utf-8"))
    for key in ("totals", "metrics", "issues", "errors"):
        if snapshot[key] != report[key]:
            raise ValueError(f"Quality snapshot mismatch: {key}")
    docs = list((data / "documents").glob("*.json"))
    if len(docs) != report["totals"]["sources"]:
        raise ValueError("Incomplete document set")
    # A compact pack must reproduce every published body under the same source ID.
    resources = json.loads((data / "resources.json").read_text(encoding="utf-8"))["items"]
    references = {r["source_id"]: r["search_pack"] for r in resources}
    bodies = {}
    for pack in (data / "search").glob("pack-*.json"):
        raw = pack.read_bytes()
        key = hashlib.sha256(raw).hexdigest()[:16]
        if pack.stem != "pack-" + key:
            raise ValueError("Search pack checksum mismatch")
        for group in json.loads(raw):
            for sid in group["ids"]:
                if sid in bodies or references.get(sid) != key:
                    raise ValueError("Unexpected search pack member")
                bodies[sid] = group["body"]
    if len(bodies) != len(docs) or len(resources) != len(docs):
        raise ValueError("Incomplete search packs")
    hits = 0
    for p in docs:
        doc = json.loads(p.read_text(encoding="utf-8"))
        if bodies.get(doc["source_id"]) != doc["body"]:
            raise ValueError("Search pack body mismatch")
        for term in doc["glossary"]:
            if term["locator_status"] == "source_only":
                continue
            anchor = term.get("locator_anchor")
            if (not anchor or term["source_id"] != doc["source_id"]
                    or not term["anchor_or_url"].endswith("#" + anchor)
                    or f'id="{anchor}"' not in doc["html"]):
                raise ValueError(f"Missing locator: {term['term_id']}")
            hits += 1
    if hits != report["metrics"]["term_hits"]:
        raise ValueError("Missing term references")
    for p in data.rglob("*.json"):
        if gzip.decompress(Path(str(p) + ".gz").read_bytes()) != p.read_bytes():
            raise ValueError(f"Invalid static gzip copy: {p}")
    for path in site.rglob("*"):
        if path.is_file() and (path.name.startswith(".env") or path.suffix.lower() in {".db", ".sqlite3", ".zip"}):
            raise ValueError(f"Private file in release: {path}")


def check_originals(root, site):
    site = Path(site)
    candidates, conflicts = publication_candidates(root)
    expected = Counter((sid, digest) for _, _, digest, ids in candidates for sid in ids)
    actual = Counter()
    for path in (site / "originals").rglob("*.pdf"):
        actual[path.parent.name, hashlib.sha256(path.read_bytes()).hexdigest()] += 1
    manifest = json.loads((site / "manifest.json").read_text(encoding="utf-8"))
    if (conflicts or not expected or actual != expected
            or manifest["original_count"] != sum(actual.values())):
        raise ValueError(f"Verified PDF coverage mismatch: {sum(actual.values())}/{sum(expected.values())}")
    print("Verified PDF copies:", sum(actual.values()))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", type=Path, default=Path(".cache/library.sqlite3"))
    parser.add_argument("--site", type=Path, required=True)
    parser.add_argument("--require-originals", action="store_true")
    args = parser.parse_args()
    report = quality(args.database)
    failures = check_catalog(Path.cwd(), args.database, report)
    if failures:
        raise SystemExit("\n".join(failures))
    check_site(args.site, report)
    if args.require_originals:
        check_originals(Path.cwd(), args.site)
    print(json.dumps(report["metrics"], ensure_ascii=False))


if __name__ == "__main__":
    main()
