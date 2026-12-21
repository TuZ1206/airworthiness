"""Build a private, self-contained review page and two editable CSV packets."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from airworthiness.review_workbench import OPINION_FIELDS, build_packet, read_opinions, validate_opinions


def csv_safe(value):
    text = str(value or "")
    return "'" + text if re.match(r"^\s*[=+@\-]", text) else text


def write_sheet(path, packet, kind):
    detail = ("entity_type", "entity_id", "name", "summary", "chapter", "status",
              "review_status", "item_status", "basis_source_ids", "data_version")
    if kind == "references":
        detail += ("source_id", "title", "code", "date", "document_status", "content_kind", "source_status",
                   "source_locator", "label", "quote", "reason", "url", "reader", "original_sha256", "body_sha256")
    else:
        detail += ("refs",)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=[*detail, *OPINION_FIELDS], lineterminator="\r\n")
        writer.writeheader()
        for entry in packet[kind]:
            row = {k: entry[k] for k in detail}
            if "refs" in row:
                row["refs"] = ";".join(row["refs"])
            if "reader" in row:
                row["reader"] = "http://127.0.0.1:5000" + row["reader"]
            row.update(key=entry["key"], fingerprint=entry["fingerprint"], data_signature=packet["data_signature"])
            writer.writerow({key: csv_safe(value) for key, value in row.items()})


def write_packet(output, packet):
    template = (ROOT / "scripts/review_workbench.html").read_text(encoding="utf-8")
    raw = json.dumps(packet, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    html = template.replace("__PACKET__", raw)
    output.mkdir(parents=True, exist_ok=True)
    names = ("index.html", "chapter01.csv", "references.csv", "manifest.json")
    # Avoid overwriting reviewer input if someone edited a distributed blank CSV in place.
    for name in names[1:3]:
        path = output / name
        if path.exists():
            with path.open(encoding="utf-8-sig", newline="") as f:
                if any(any(row.get(k) for k in OPINION_FIELDS[3:]) for row in csv.DictReader(f)):
                    raise ValueError(f"{name} 已填写意见，请另选输出目录。")
    write_sheet(output / "chapter01.csv", packet, "pilot")
    write_sheet(output / "references.csv", packet, "references")
    (output / "index.html").write_bytes(html.encode("utf8"))
    sums = {name: hashlib.sha256((output / name).read_bytes()).hexdigest() for name in names[:3]}
    manifest = {"schema": packet["schema"], "data_signature": packet["data_signature"],
                "html_sha256": sums["index.html"], "files": sums, "counts": packet["counts"],
                "references": len(packet["references"]), "chapter01": len(packet["pilot"])}
    (output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                          encoding="utf-8", newline="\n")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / ".cache/review-phase5")
    parser.add_argument("--check-opinions", type=Path, help="只读复核 JSON 或 CSV 意见，按当前数据重算指纹。")
    args = parser.parse_args()
    packet = build_packet(ROOT)
    if args.check_opinions:
        count = validate_opinions(packet, read_opinions(args.check_opinions))
        print(f"{count} 条意见与当前审核包一致。尚未认证审核人，不改变任何正式状态。")
        return
    print(json.dumps(write_packet(args.output, packet), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc)) from exc
