"""Read-only validation and offline presentation of the phase-six source checks."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import file_digest, sha256
from html import escape
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from airworthiness.extraction_risks import SCANS, SYMBOL

LEVELS = {
    "scan_detail": "扫描重点核图",
    "formula": "公式原图定位",
    "glyph_sample": "首处符号抽查",
    "scan_layout": "扫描版面浏览",
    "automated": "仅自动检查",
}
ACCESS = {
    "local_pdf": "已核原件",
    "verification_required": "待验证码",
    "copyright_restricted": "版权受限",
    "identity_unverified": "身份待核",
}


def read_inputs():
    def read(name):
        return json.loads((ROOT / name).read_text(encoding="utf-8"))

    return (read("docs/phase6_sources/observations.json"),
            read("docs/data-quality-report.json")["extraction_risks"],
            read("data/verification/standards-review.json")["standards"])


def require(ok, label):
    if not ok:
        raise ValueError(f"核查记录与依据不符，请重新比对 {label}")


def validate(log, risks, standards):
    """Check coverage and provenance without converting earlier observations to approvals."""
    source_map = {r["source_id"]: r for r in risks}
    ids = [sid for d in log["documents"] for sid in d["source_ids"]]
    require(Counter(ids) == Counter(r["source_id"] for r in risks), "正文登记")
    require(len({d["body_sha256"] for d in log["documents"]}) == len(log["documents"]), "重复正文")
    pages, visual, flagged = set(), set(), set()
    counts = Counter()
    for d in log["documents"]:
        sid = d["source_id"]
        require(sid in d["source_ids"], sid)
        files = d["originals"]
        expected = set()
        for alias in d["source_ids"]:
            risk = source_map[alias]
            require(risk["body_sha256"] == d["body_sha256"], alias)
            expected.update(risk["locations"])
        flagged.update((sid, loc) for loc in expected)
        scan = files["主文"]["sha256"] in SCANS
        if scan:
            expected = {f"页 {n}" for n in range(1, files["主文"]["pages"] + 1)}
        require(Counter(s["location"] for s in d["samples"]) == Counter(expected), sid)
        for item in d["samples"]:
            loc, n, level = item["location"], item["pdf_page"], item["scope"]
            origin = files["附录" if "附录" in loc else "主文"]
            key = (origin["sha256"], n)
            require(level in LEVELS and 0 < n <= origin["pages"] and item["finding"], sid + loc)
            if loc.startswith("行 "):
                require(level == "formula" and item.get("line_codepoints"), sid + loc)
            else:
                require(n == int(loc.removeprefix("页 ").removeprefix("附录")), sid + loc)
                if scan:
                    require(item.get("ocr_chars", -1) >= 0 and
                            0 <= item.get("dark_pixels_per_million", -1) <= 1_000_000, sid + loc)
                    required = "scan_detail" if (sid, loc) in flagged else (
                        "scan_layout" if sid == "CH08-S007" else "automated")
                    require(level == required, sid + loc)
                else:
                    require(level == "glyph_sample" and len(item.get("first_bbox_pt", [])) == 4
                            and item.get("pdf_symbol_count", 0) > 0, sid + loc)
            pages.add(key)
            if level != "automated":
                visual.add(key)
            counts[level] += 1

    ref = {s["standard_code"]: s for s in standards}
    require(Counter(s["standard_code"] for s in log["standards"]) == Counter(ref.keys()), "标准目录")
    for s in log["standards"]:
        code = s["standard_code"]
        r = ref[code]
        require(s["source_ids"] == [x["source_id"] for x in r["sources"]], code)
        require(s["access"] == r["access"] and s["status"] == r["status"], code)
        require((s.get("title"), s.get("published"), s.get("effective")) ==
                (r["title"], r["publish_date"], r["implementation_date"]), code)
        if s["access"] == "local_pdf":
            require(s["pdf_sha256"] == r["original"]["sha256"] and s["pages"] == r["original"]["pages"], code)
        else:
            require(not s.get("pdf_sha256") and not s.get("visual_pages"), code)
        if s["access"] == "verification_required":
            require(re.fullmatch("[0-9a-f]{64}", s.get("prompt_sha256", "")), code)
        if r.get("amendment"):
            require(s.get("amendment_sha256") and s.get("notice_sha256"), code)
    return dict(documents=len(log["documents"]), registrations=len(ids), flagged=len(flagged),
                locations=sum(counts.values()), pages=len(pages), visual_pages=len(visual),
                scopes=dict(counts), standards=len(standards),
                standard_registrations=sum(len(r["sources"]) for r in standards),
                access=dict(Counter(s["access"] for s in log["standards"])))


def verify_files(log, folders, member, standard):
    """Check supplied originals and current extracted bodies. No cache mutation."""
    import pymupdf
    from airworthiness.ingest import load_inputs

    docs = {d["source_id"]: d for d in load_inputs(ROOT)[1]}
    paths = {}
    for d in log["documents"]:
        sid = d["source_id"]
        for alias in d["source_ids"]:
            require(sha256(docs[alias]["body"].encode()).hexdigest() == d["body_sha256"], alias)
        body = docs[sid]["body"].splitlines()
        provenance = docs[sid]["body_provenance"]
        for part, original in d["originals"].items():
            source = (provenance.get("originals") or [provenance])[int(part == "附录")]
            h = original["sha256"]
            require(h == (source.get("archive_member_sha256") or source.get("pdf_sha256")
                          or source.get("original_sha256")), sid)
            path = member if original.get("member") else next(
                (p / (h + ".pdf") for p in folders if (p / (h + ".pdf")).is_file()), None)
            require(path and path.is_file(), f"{sid} {h}.pdf")
            with path.open("rb") as file:
                require(file_digest(file, "sha256").hexdigest() == h, sid)
            paths[h] = path.resolve().as_uri()
            with pymupdf.open(path) as pdf:
                require(len(pdf) == original["pages"], sid)
                for row in d["samples"]:
                    loc = row["location"]
                    if ("附录" in loc) != (part == "附录"):
                        continue
                    page = pdf[row["pdf_page"] - 1]
                    if row["scope"] == "glyph_sample":
                        marks = SYMBOL.findall(page.get_text())
                        require(len(marks) == row["pdf_symbol_count"] and
                                f"U+{ord(marks[0]):04X}" == row["first_codepoint"], sid + loc)
                    elif loc.startswith("行 "):
                        glyphs = SYMBOL.findall(body[int(loc.split()[1]) - 1])
                        require([f"U+{ord(ch):04X}" for ch in glyphs] == row["line_codepoints"], sid + loc)
                    elif "dark_pixels_per_million" in row:
                        pix = page.get_pixmap(matrix=pymupdf.Matrix(.6, .6), colorspace=pymupdf.csGRAY)
                        ratio = round(sum(x < 190 for x in pix.samples) * 1_000_000 / len(pix.samples))
                        require(abs(ratio - row["dark_pixels_per_million"]) <= 500, sid + loc)
    with standard.open("rb") as file:
        actual = file_digest(file, "sha256").hexdigest()
    require(actual == next(r["pdf_sha256"] for r in log["standards"] if "pdf_sha256" in r), "HB 8605")
    return paths


def remote(url, label):
    parsed = urlsplit(url)
    require(parsed.scheme == "https" and parsed.hostname in {
        "www.caac.gov.cn", "xxgk.mot.gov.cn", "openstd.samr.gov.cn",
        "std.samr.gov.cn", "hbba.sacinfo.org.cn"}, "官方链接")
    return f'<a href="{escape(url)}" rel="noreferrer">{escape(label)}</a>'


def render(log, standards, stats, paths):
    pieces = []
    for d in sorted(log["documents"], key=lambda d: (d["source_id"] not in
                    ("CH05-S013", "CH08-S007", "CH02-S030"), d["source_id"])):
        sid = d["source_id"]
        rows = []
        for r in d["samples"]:
            part = "附录" if "附录" in r["location"] else "主文"
            original = d["originals"][part]
            page = r["pdf_page"]
            h = original["sha256"]
            local = f'<a href="{escape(paths[h])}#page={page}">本地原件</a>' if h in paths else ""
            url = original["url"]
            link = remote(url, "官方压缩包") if original.get("member") else remote(url + f"#page={page}", "官方入口")
            printed = f' · 印刷 {r["printed_page"]}' if r.get("printed_page") else ""
            if "ocr_chars" in r:
                metric = f'OCR {r["ocr_chars"]} 字符 · 暗像素 {r["dark_pixels_per_million"]} ppm'
            elif "first_codepoint" in r:
                metric = f'首处 {r["first_codepoint"]} · 本页共 {r["pdf_symbol_count"]} 个可疑字符'
            else:
                metric = " ".join(r["line_codepoints"])
            scope = r["scope"]
            rows.append(f'<tr data-scope="{scope}"><td>{escape(r["location"])}<small>'
                        f'{part} PDF {page}{printed}</small>{local} {link}</td>'
                        f'<td>{LEVELS[scope]}<small>{escape(metric)}</small></td><td>{escape(r["finding"])}</td></tr>')
        hashes = " · ".join(f'{part} {f["sha256"]}' for part, f in d["originals"].items())
        pieces.append(f'<section data-doc="{sid}"><h3>{escape(d["document_code"])}　{sid}</h3>'
                      f'<small>关联登记　{escape("、".join(d["source_ids"]))}</small>'
                      f'<details><summary>核对文件指纹</summary><code>{escape(hashes)}</code></details>'
                      f'<table><thead><tr><th>提取位置与原件</th><th>复核方式</th><th>观察与限制</th></tr></thead>'
                      f'<tbody>{"".join(rows)}</tbody></table></section>')
    std = {r["standard_code"]: r for r in standards}
    stdrows = []
    for r in log["standards"]:
        e = std[r["standard_code"]]
        links = remote(e["status_url"], "身份与状态")
        if e.get("access_url"):
            links += "　" + remote(e["access_url"], "官方入口")
        if e.get("amendment"):
            links += "　" + remote(e["amendment"]["status_url"], "修改单")
        stdrows.append(f'<tr><td>{escape(r["standard_code"])}<small>{escape("、".join(r["source_ids"]))}</small>'
                       f'{links}</td><td>{escape(r["status"])} · {ACCESS[r["access"]]}'
                       f'<small>{escape(r.get("title", "题名待核"))}</small></td><td>{escape(r["finding"])}</td></tr>')
    t = log["table_candidates"]
    grid = "".join("<tr>" + "".join(f"<td>{escape(x)}</td>" for x in [k, row, *t[k][row]]) + "</tr>"
                   for k in ("408", "412") for row in ("A", "E"))
    options = "".join(f'<option value="{key}">{label}</option>' for key, label in LEVELS.items())
    template = (ROOT / "docs/phase6_sources/template.html").read_text(encoding="utf-8")
    return template.format(date=log["checked_at"], stats=stats, sections="".join(pieces),
                           options=options, standards="".join(stdrows), grid=grid)


def main():
    parser = argparse.ArgumentParser(description="校验第六阶段补充记录并生成本地核查索引")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--originals", type=Path, action="append", help="可重复，存放以 SHA-256 命名的 PDF")
    parser.add_argument("--archive-member", type=Path)
    parser.add_argument("--hb", type=Path, default=ROOT / ".cache/controlled-standards/HB-8605-2021.pdf")
    args = parser.parse_args()
    log, risks, standards = read_inputs()
    stats = validate(log, risks, standards)
    if args.originals and args.out.resolve().is_relative_to(ROOT):
        parser.error("带本机原件路径的索引请输出到仓库外。")
    paths = verify_files(log, args.originals, args.archive_member, args.hb) if args.originals else {}
    stats["verified_local_pdfs"] = len(paths)
    html = render(log, standards, stats, paths)
    args.out.mkdir(parents=True, exist_ok=True)
    report = {**log, "summary": stats}
    for row in report["standards"]:
        ref = next(s for s in standards if s["standard_code"] == row["standard_code"])
        row.update(status_url=ref["status_url"], access_url=ref["access_url"], registrations=ref["sources"])
        if ref.get("amendment"):
            row["amendment"] = ref["amendment"]
    (args.out / "review.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (args.out / "index.html").write_text(html, encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False))


if __name__ == "__main__":
    main()
