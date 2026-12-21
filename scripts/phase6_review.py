"""Read-only engineering preflight of the nine knowledge maps. Never issues a grant."""
from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import sys
import unicodedata

import pymupdf
from bs4 import BeautifulSoup
from jinja2 import Environment, FileSystemLoader, StrictUndefined

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from airworthiness.acquire_http import Fetcher, AcquisitionError, canonical_url
from airworthiness.ingest import load_inputs
from airworthiness.knowledge_maps import load_knowledge_maps, load_review_ledger, public_map, node_context
from airworthiness.originals import original_snapshot
from airworthiness.review_evidence import (approved, approved_source, evidence_refs, location_matches,
                                          review_target, source_snapshot)
from airworthiness.review_workbench import build_packet, data_signature

BASE = "http://127.0.0.1:5000"
ORDER = ["ch01", "ch02", "ch06", "ch03", "ch04", "ch05", "ch07", "ch08", "ch09"]
R6 = "https://xxgk.mot.gov.cn/jigou/fgs/202611/t20261130_4228946.html"
R6_DATE = date(2027, 1, 1)
CONFIG = SCRIPTS / "phase6_review_notes.json"
TEMPLATE = SCRIPTS / "phase6_review.html"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def compact(text):
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


def check_page(quote, pages, declared):
    """Do not substitute a different hit when a labelled page is wrong."""
    needle = compact(quote)
    if len(needle) < 8:
        return None, "短引不足"
    if declared:
        if needle in pages.get(declared, ""):
            return declared, "原页匹配"
        return None, "原页不符"
    hits = [p for p, text in pages.items() if needle in text]
    if len(hits) == 1 and pages[hits[0]].count(needle) == 1:
        return hits[0], "补页匹配"
    return None, "多处命中" if hits else "原件未命中"


def mirror_bytes(folder, url):
    key = sha(canonical_url(url).encode())
    raw = folder / (key + ".bin")
    try:
        meta = json.loads((folder / (key + ".json")).read_text("utf8"))
        if meta["request_url"] != url or meta["url"] != url or not 0 < raw.stat().st_size <= 64 * 1024**2:
            return None
        data = raw.read_bytes()
        return data if sha(data) == meta["original_sha256"] and len(data) == meta["size"] else None
    except (OSError, KeyError, ValueError, TypeError):
        return None


def member_bytes(data, provenance):
    """Only a known archive digest can reach tar. Stdout only, no extraction paths."""
    if not data or sha(data) != (provenance.get("original_sha256") or provenance.get("pdf_sha256")):
        return None
    expected = provenance.get("archive_member_sha256")
    if expected:
        try:
            with tempfile.TemporaryDirectory() as temp:
                archive = Path(temp) / "source.rar"
                archive.write_bytes(data)
                data = subprocess.run(["tar", "-xOf", str(archive)], capture_output=True,
                                      check=True, timeout=50).stdout
        except (OSError, subprocess.SubprocessError):
            return None
        if sha(data) != expected:
            return None
    return data if data.lstrip().startswith(b"%PDF-") else None


class Originals:
    def __init__(self, root, notes, fetch=False):
        self.root = root
        self.index = notes["sources"]
        self.folder = root / ".cache/phase6-review-originals"
        self.fetcher = Fetcher(self.folder, timeout=(6, 50), deadline=180, max_bytes=64*1024**2) if fetch else None
        self.pages, self.web = {}, {}

    def download(self, url):
        if not url:
            return None
        raw = mirror_bytes(self.folder, url)
        if raw is None and self.fetcher:
            try:
                self.fetcher.fetch(url)
            except AcquisitionError as exc:
                print(f"未取得 {url} {exc}", file=sys.stderr)
            raw = mirror_bytes(self.folder, url)
        return raw

    def audit(self, doc, ref):
        sid = doc["source_id"]
        config = self.index.get(doc["document_code"], {})
        official = config.get("official", doc["url"])
        result = {"official": canonical_url(official), "page": None, "pdf": "", "checked_sha256": "",
                  "match": "无可核短引", "origin": "", "total_pages": 0}
        quote = ref.get("quote")
        if ref.get("status") == "仅导航":
            path = self.root / ".cache/controlled-standards/HB-8605-2021.pdf"
            raw = path.read_bytes() if path.is_file() else None
            result["match"] = "受控原件待核"
            if raw and sha(raw) == ref.get("original_sha256"):
                with pymupdf.open(stream=raw, filetype="pdf") as pdf:
                    if len(pdf) == 25:
                        result.update(match="受控原件哈希吻合", page=5, total_pages=len(pdf),
                                      checked_sha256=sha(raw), origin="仅验证版本及页数，不公开原文")
            return result
        if not quote:
            return result
        if not location_matches(ref, doc):
            raise ValueError(f"{sid} 的短引与锚点失配")
        if doc["content_kind"] == "fulltext":
            if official not in self.web:
                raw = self.download(official)
                text = BeautifulSoup(raw.decode("utf-8"), "html.parser").get_text() if raw else ""
                self.web[official] = compact(text), sha(raw) if raw else ""
            body, digest = self.web[official]
            result.update(checked_sha256=digest, origin="新版官网页面，单独比对文字，不作旧网页同哈希声明",
                          match=("官网文字匹配" if compact(quote) in body else "官网文字不符") if body else "网页副本缺失")
            return result
        label = ref.get("label", "")
        match = re.search(r"(?:PDF|主文)\s*第\s*(\d+)\s*页", label)
        number = int(match[1]) if match else None
        attach = re.search(r"附件\s*(\d+)", label)
        index = int(attach[1]) if attach else 0
        provenance = doc["body_provenance"]
        part = (provenance.get("originals") or [provenance])[index]
        expected = part.get("archive_member_sha256") or part.get("original_sha256") or part["pdf_sha256"]
        external = config.get("attachment")
        if expected not in self.pages:
            stream = original_snapshot(self.root, doc, index)
            data = stream.getvalue() if stream is not None else member_bytes(self.download(external), part)
            pages, origin = {}, ""
            if data and sha(data) == expected:
                with pymupdf.open(stream=data, filetype="pdf") as pdf:
                    pages = {page.number + 1: compact(page.get_text()) for page in pdf}
                origin = "馆内原件" if stream else ("官网压缩包及成员双重校验" if part.get("archive_member_sha256")
                                                 else "新版官网同哈希原件")
            self.pages[expected] = pages, origin
        pages, origin = self.pages[expected]
        if not pages:
            result.update(match="缺同哈希原件")
            return result
        page, verdict = check_page(quote, pages, number)
        link = external if origin != "馆内原件" else f"{BASE}/api/documents/{sid}/original" + (f"?index={index}" if index else "")
        if page and not link.lower().endswith(".rar"):
            link += f"#page={page}"
        result.update(page=page, match=verdict, origin=origin, pdf=link, checked_sha256=expected, total_pages=len(pages))
        return result


def gate(payload, docs, ledger):
    """Count independently valid grants and the graph that actually survives dependencies."""
    nodes, edges = payload["nodes"], payload["relations"]
    refs = [ref for ent in nodes + edges for ref in evidence_refs(ent)]
    sids = sorted({r["source_id"] for r in refs})
    items = [(kind, item) for kind, group in (("knowledge_node", nodes), ("knowledge_relation", edges),
                                                ("knowledge_map", [payload])) for item in group]
    checks = {sid: approved_source(sid, ledger, docs) for sid in sids}
    for kind, item in items:
        eid = review_target(kind, item, docs, payload["version"])["entity_id"]
        checks[eid] = approved(kind, item, ledger, docs, payload["version"])
    visible = public_map(payload, ledger, docs)
    exported = visible.get("nodes", []) + visible.get("relations", [])
    count = sum(len(item["source_refs"]) for item in exported)
    full = (all(checks.values()) and visible["available"] and len(exported) == len(nodes) + len(edges)
            and count == len(refs))
    return {"required": len(checks), "signed": sum(checks.values()), "passed": full, "checks": checks,
            "available": visible["available"], "nodes": len(visible.get("nodes", [])),
            "relations": len(visible.get("relations", [])), "visible_refs": count,
            "bound": sum(location_matches(ref, docs[ref["source_id"]]) for ref in refs),
            "sources": len(sids), "ref_total": len(refs)}


def exercise():
    """Simulated grants reference only imaginary objects and never leave this function."""
    sid, first = "fixture-source", "fixture-A"
    quote = "隔离测试材料仅用于检验状态变化。"
    doc = dict(source_id=sid, chapter_id="test", title="测试附件", document_code="TEST-v1",
               document_status="effective", review_status="approved", content_kind="extracted",
               sha256="1" * 64, url="https://example.invalid/", body="第九条 测试条款\n\n" + quote,
               body_provenance={"original_sha256": "2" * 64, "markdown_sha256": "3" * 64})
    nodes = [dict(knowledge_node_id=n, name=n, summary="测试", review_status="approved",
                  source_refs=[dict(source_id=sid, source_locator="clause-9", quote=quote)])
             for n in (first, "fixture-B")]
    edge = dict(knowledge_relation_id="fixture-edge", from_node_id=first, to_node_id="fixture-B",
                type="组成", review_status="approved", source_refs=deepcopy(nodes[0]["source_refs"]))
    graph = dict(chapter_id="test", title="虚构章", version="fixture-v1", review_status="approved",
                 nodes=nodes, relations=[edge])
    ledger = {}
    for kind, item in [("source", doc), ("knowledge_map", graph), ("knowledge_relation", edge),
                       ("knowledge_node", nodes[0]), ("knowledge_node", nodes[1])]:
        target = review_target(kind, item, {sid: doc}, graph["version"])
        ledger[kind, target["entity_id"]] = dict(target, review_status="approved", reviewer="隔离测试",
                                               reviewed_at="2021-01-01T00:00:00Z")
    scenarios = [
        ("对照组", None, None, (5, 2, 1, True)),
        ("来源被撤销", ("source", sid), "revoked", (4, 0, 0, False)),
        ("来源退回修改", ("source", sid), "update_required", (4, 0, 0, False)),
        ("首节点被拒绝", ("knowledge_node", first), "rejected", (4, 1, 0, False)),
        ("单条关系被拒绝", ("knowledge_relation", "fixture-edge"), "rejected", (4, 2, 0, True)),
        ("章图被撤销", ("knowledge_map", "test"), "revoked", (4, 0, 0, False)),
        ("原件哈希变化", None, "hash", (0, 0, 0, False)),
        ("来源文号换版", None, "revision", (0, 0, 0, False)),
        ("节点摘要变化", None, "summary", (3, 0, 0, False)),
        ("证据定位变化", None, "anchor", (3, 0, 0, False)),
    ]
    report = []
    for name, key, change, expected in scenarios:
        g, docs, rows = deepcopy(graph), {sid: deepcopy(doc)}, deepcopy(ledger)
        if key:
            rows[key] = {**rows[key], "review_status": change}
        elif change == "hash":
            docs[sid]["body_provenance"]["original_sha256"] = "4" * 64
        elif change == "revision":
            docs[sid]["document_code"] = "TEST-v2"
        elif change == "summary":
            g["nodes"][0]["summary"] += "更改"
        elif change == "anchor":
            g["nodes"][0]["source_refs"][0]["source_locator"] = "clause-10"
        status = gate(g, docs, rows)
        context = bool(node_context(g, first, rows, docs))
        observed = (status["signed"], status["nodes"], status["relations"], context)
        if observed != expected or status["passed"] != (change is None):
            raise ValueError(f"隔离演练异常 {name} {observed}")
        report.append(dict(name=name, signed=observed[0], nodes=observed[1], relations=observed[2],
                           context=context, passed=status["passed"]))
    return report


def validate_scope(packet, config):
    refs = packet["references"]
    pilot = packet["pilot"]
    keys = {r["key"] for r in refs}
    if (len(refs) != 146 or len(keys) != 146 or keys != set(config["questions"]) or len(pilot) != 17
            or {r["key"] for r in pilot} != set(config["pilot"])
            or set(config["alternatives"]) != {r["key"] for r in refs if r["status"] == "待补依据"}):
        raise ValueError("审核对象或候选范围变化，请先复核逐项建议。")
    facts = [[r.get(k, "") for k in ("key", "name", "summary", "code", "date", "source_locator",
                                      "quote", "status", "original_sha256", "body_sha256")] for r in refs]
    stamp = sha(json.dumps(sorted(facts), ensure_ascii=False).encode())
    if stamp != config["content_sha256"]:
        raise ValueError("文号、版本、正文、定位或主张发生变化。旧建议不能沿用。")


def preflight(root, fetch=False):
    root = Path(root)
    config = json.loads(CONFIG.read_text("utf8"))
    packet = build_packet(root)
    validate_scope(packet, config)
    chapters, records, _, problems, _ = load_inputs(root)
    docs = {rec["source_id"]: rec for rec in records}
    _, ledger, errors = load_review_ledger(root)
    maps, _, issues = load_knowledge_maps(root, chapters, records, ledger)
    if errors or problems or issues:
        raise ValueError("\n".join(problems + errors + issues))
    audit = Originals(root, config, fetch)
    gates = {c: gate(maps[c], docs, ledger) for c in ORDER}
    by_id = {item["knowledge_relation_id"]: item for m in maps.values() for item in m["relations"]}
    pilot, refs = packet["pilot"], packet["references"]
    for item in pilot:
        item["signed"] = gates["ch01"]["checks"][item["entity_id"]]
        item["advice"] = config["pilot"][item["key"]]
    for r in refs:
        key, sid = r["key"], r["source_id"]
        doc = docs[sid]
        if (r["code"], r["date"], r["body_sha256"]) != (doc["document_code"], doc["publish_date"],
                                                         source_snapshot(doc)["body_sha256"]):
            raise ValueError(f"{key} 台账文号、日期或正文指纹不一致")
        r.update(audit=audit.audit(doc, r), advice=config["questions"][key],
                 section=config["sections"].get(key, ""), alternative=None,
                 reader=BASE + r["reader"], dependents=[], priority=r["chapter"] in ("ch02", "ch06"))
        if r["entity_id"] in by_id:
            edge = by_id[r["entity_id"]]
            r["dependents"] = [edge["from_node_id"], edge["to_node_id"]]
        if key in config["alternatives"]:
            other, anchor, page, section, quote = config["alternatives"][key]
            candidate = dict(source_id=other, source_locator=anchor, quote=quote, label=f"PDF 第{page}页")
            candidate.update(code=docs[other]["document_code"], section=section,
                             reader=f"{BASE}/chapters/{r['chapter']}?source={other}#reading-{anchor}",
                             audit=audit.audit(docs[other], candidate))
            r["alternative"] = candidate
    if data_signature(root) != packet["data_signature"]:
        raise ValueError("预审期间工作台数据变化，请重试")
    remainder = [r for r in refs if r["chapter"] != "ch01"]
    matches = [r for r in refs if r["quote"]]
    alternatives = [r["alternative"] for r in refs if r["alternative"]]
    summary = {
        "pilot_items": len(pilot), "pilot_signed": gates["ch01"]["signed"],
        "pilot_passed": gates["ch01"]["passed"], "public_maps": sum(g["available"] for g in gates.values()),
        "chapters_passed": sum(g["passed"] for g in gates.values()),
        "following": len(remainder), "following_status": dict(Counter(r["status"] for r in remainder)),
        "priority": sum(r["priority"] for r in refs),
        "matches": dict(Counter(r["audit"]["match"] for r in matches)),
        "recovered_marked": sum(r["audit"]["match"] == "原页匹配" and r["audit"]["origin"] != "馆内原件"
                                for r in remainder),
        "alternatives_checked": sum(x["audit"]["match"] == "原页匹配" for x in alternatives),
        "unverified": [r["key"] for r in matches if r["audit"]["match"] not in
                       {"原页匹配", "补页匹配", "官网文字匹配"}],
    }
    return dict(schema="phase6-preflight-v1", data_signature=packet["data_signature"], summary=summary,
                notes_sha256=sha(CONFIG.read_bytes()), as_of=date.today().isoformat(),
                chapters=packet["chapters"], gates=gates, pilot=pilot, references=refs, exercise=exercise())


def render(report):
    env = Environment(loader=FileSystemLoader(SCRIPTS), autoescape=True,
                      trim_blocks=True, lstrip_blocks=True)
    refs = {r["key"]: r for r in report["references"]}
    per_chapter = {c: [r for r in refs.values() if r["chapter"] == c] for c in ORDER}
    return env.get_template(TEMPLATE.name).render(**report, order=ORDER, groups=per_chapter,
                                                  ref_by_key=refs, r6=R6, r6_due=date.fromisoformat(
                                                      report["as_of"]) >= R6_DATE)


def write_report(output, report):
    """Never replace a previous workbench or output a file inside the formal data trees."""
    output = Path(output).resolve()
    if (output.is_relative_to(ROOT / "data") or (output / "chapter01.csv").exists()
            or (output / "references.csv").exists()
            or output.is_relative_to((ROOT / ".cache/review-phase5").resolve())):
        raise ValueError("请指定独立的第六阶段输出目录，不能覆盖正式数据或上版审核包。")
    output.mkdir(parents=True, exist_ok=True)
    files = {"preflight.html": render(report), "preflight.json": json.dumps(report, ensure_ascii=False, indent=2) + "\n"}
    for name, text in files.items():
        path = output / name
        if path.resolve().parent != output:
            raise ValueError("输出路径超出预审目录")
        path.write_bytes(text.encode("utf8"))
    hashes = {name: sha(text.encode("utf8")) for name, text in files.items()}
    path = output / "preflight.sha256"
    if path.resolve().parent != output:
        raise ValueError("校验文件路径超出预审目录")
    path.write_text("".join(f"{digest}  {name}\n" for name, digest in hashes.items()), "utf8", newline="\n")


def check_output(root, output):
    output = Path(output)
    names = ["preflight.html", "preflight.json"]
    expected = "".join(f"{sha((output / name).read_bytes())}  {name}\n" for name in names)
    if expected != (output / "preflight.sha256").read_text("utf8"):
        raise ValueError("交付文件校验不符")
    report = json.loads((output / names[1]).read_text("utf8"))
    if report["data_signature"] != data_signature(root) or report["notes_sha256"] != sha(CONFIG.read_bytes()):
        raise ValueError("工作台输入或预审意见底稿已变更，请重新核验。")
    if report["as_of"] < R6_DATE.isoformat() <= date.today().isoformat():
        raise ValueError("已跨修订施行日，须重新核实 CCAR-21 版本。")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / ".cache/phase6-review")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fetch", action="store_true", help="从新版民航局官网取得缺失的五个附件和四份网页副本")
    mode.add_argument("--check", action="store_true", help="仅比对输出哈希与当前工作台输入版本")
    parser.add_argument("--strict", action="store_true", help="任一短引、建议替代引文或受控原件缺原件校验时返回 2")
    parser.add_argument("--require-passed", action="store_true", help="第一章正式签审未完成时返回 3")
    args = parser.parse_args()
    if args.check:
        report = check_output(ROOT, args.output)
    else:
        report = preflight(ROOT, args.fetch)
        write_report(args.output, report)
    summary = report["summary"]
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if args.strict and (summary["unverified"] or summary["alternatives_checked"] != 6 or
                        any(r["status"] == "仅导航" and r["audit"]["match"] != "受控原件哈希吻合"
                            for r in report["references"])):
        return 2
    if args.require_passed and (not summary["pilot_passed"] or date.today() >= R6_DATE):
        return 3
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError) as exc:
        raise SystemExit(f"预审无法完成 {exc}") from exc
