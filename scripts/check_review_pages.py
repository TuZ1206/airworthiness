"""Independently compare the workbench's proposed page numbers against verified local PDF bytes."""
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from airworthiness import catalog
from airworthiness.navigation_index import compact
from airworthiness.originals import original_snapshot
from airworthiness.review_evidence import current_documents
from airworthiness.review_workbench import data_signature


def check_pages(root):
    folder = root / ".cache/review-phase5"
    manifest = json.loads((folder / "manifest.json").read_text("utf8"))
    sheet = folder / "references.csv"
    if (manifest["data_signature"] != data_signature(root)
            or hashlib.sha256(sheet.read_bytes()).hexdigest() != manifest["files"][sheet.name]):
        raise ValueError("审核包不一致，请用本机启动脚本重新生成空白审核包。")
    with sheet.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    db = root / ".cache/library.sqlite3"
    catalog.ensure_catalog(root, db)
    with catalog.connect(db) as conn:
        docs = current_documents(conn)
    counts = Counter()
    lines, cache = [], {}
    for row in rows:
        if row["status"] != "候选定位":
            continue
        sid = row["source_id"]
        doc = docs[sid]
        if (doc.get("evidence_restricted") or doc["document_status"] != "effective"
                or not row["quote"] or row["quote"] not in doc["body"]):
            raise ValueError(f"{sid} 状态或正文已变化。")
        location = re.search(r"PDF 第(\d+)页", row["label"])
        label = row["label"]
        if doc["content_kind"] == "fulltext":
            status = "网页正文"
        elif not location:
            status = "缺页标"
        else:
            number = int(location[1])
            match = re.search(r"附件 (\d+)", label)
            index = int(match[1]) if match else 0
            key = sid, index, number
            if key not in cache:
                stream = original_snapshot(root, doc, index)
                cache[key] = None
                if stream is not None:
                    with pymupdf.open(stream=stream, filetype="pdf") as pdf:
                        cache[key] = compact(pdf[number-1].get_text()) if 1 <= number <= len(pdf) else ""
            if cache[key] is None:
                status = "无本地原件"
            else:
                extra = f"?index={index}" if index else ""
                label = f"[{label}](http://127.0.0.1:5000/api/documents/{sid}/original{extra}#page={number})"
                status = "同页匹配" if compact(row["quote"]) in cache[key] else "须人工核页"
        counts[status] += 1
        lines.append(f"| [{row['key']}]({row['reader']}) | {row['code']} | {label} | {status} |")
    return counts, lines, manifest["data_signature"]


if __name__ == "__main__":
    summary, rows, version = check_pages(ROOT)
    text = ["# 第二至九章候选短引与 PDF 页面对照", "",
            "仅核对候选定位。先验证工作台批次和原件哈希，再按物理页提取文字，统一全半角、大小写并忽略空白，检查短引是否在同一页连续出现。"
            "同页匹配不证明整条主张成立，涉及公式、表格、图形、扫描或适用范围的内容需由审核人看原件。", "",
            "、".join(f"{k} {v} 处" for k, v in summary.items()) + f"。共 {len(rows)} 处。", "",
            f"工作台批次 \u0060{version}\u0060。正文和 PDF 链接需先启动本机演示。", "",
            "| 引用编号与正文 | 文号 | 阅读器定位 | 原件核查 |", "|---|---|---|---|", *rows]
    (ROOT / ".cache/review-phase5/pages.md").write_text("\n".join(text) + "\n", encoding="utf8")
    print(dict(summary))
