"""Verify the local HB 8605 copy without adding its contents to published data."""
import argparse
import hashlib
import json
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description="核对 HB 8605-2021 的本地原件与候选定位")
    parser.add_argument("pdf", nargs="?", type=Path,
                        default=ROOT / ".cache/controlled-standards/HB-8605-2021.pdf")
    path = parser.parse_args().pdf
    ledger = json.loads((ROOT / "data/verification/standards-review.json").read_text(encoding="utf-8"))
    standard = next(s for s in ledger["standards"] if s["standard_code"] == "HB 8605-2021")
    expected = standard["original"]
    if not path.is_file():
        parser.error(f"未找到原件，请从备案平台取得并传入本地路径。{standard['access_url']}")
    with path.open("rb") as handle:
        if hashlib.file_digest(handle, "sha256").hexdigest() != expected["sha256"]:
            parser.error("文件哈希不一致，不能沿用旧版页码。请核对原件与版本。")
    with pymupdf.open(path) as pdf:
        if len(pdf) != expected["pages"] or standard["title"] not in "".join(pdf[0].get_text().split()):
            parser.error("页数或封面题名与核验记录不符")
        for item in standard["sources"]:
            if not all(1 <= page <= len(pdf) for page in item["pdf_pages"]):
                parser.error("候选页码超出原件范围")
            print(item["source_id"], item["locator"], "PDF", item["pdf_pages"])
    print("文件哈希、页数、题名与页码范围已核对。条款适用性仍须专业审核。")


if __name__ == "__main__":
    main()
