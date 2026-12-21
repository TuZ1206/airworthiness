"""Flag noisy spans without treating reconstructed text as the original."""
from collections import Counter
from functools import lru_cache
import re

SYMBOL = re.compile(r"[\ufffd\ue000-\uf8ff]")
MARKS = set("\uf06c\uf0a8\uf09f\uf06f\uf0fc\uf0a3\uf070\uf050\uf077")
PAGE = re.compile(r"^##\s*第\s*(\d+)\s*页")
SCANS = {
    "d01b166bde42a42de531770ff1e046f07491b7bb8daaa2951f2cdbb5b3bc4ff8":
        ("公式指数缺失", "已对照 PDF 第 10 页（印刷页 9）。概率公式指数丢失，请以原图为准，禁止直接引用 OCR 数值。", [10]),
    "42d48fa16ffb5b7091bfa61d0fd5a8e286996974dff4f2abeaa544f2e2c2e308":
        ("扫描表格错位", "已废止。封面日期和表格识别有误，第 77、78、80、97 页的编号、列及勾选项需查原件。", [1, 77, 78, 80, 97, 133]),
}


@lru_cache(maxsize=128)
def _inspect(body):
    counts = Counter(SYMBOL.findall(body))
    if not counts:
        return None
    page, part, locations = "", "", []
    for i, line in enumerate(body.splitlines(), 1):
        if line.startswith(("## 附录（", "## 官方独立附录（")):
            part = "附录"
        match = PAGE.match(line)
        if match:
            page = part + match[1]
        if SYMBOL.search(line):
            loc = "页 " + page if page else f"行 {i}"
            if not locations or locations[-1] != loc:
                locations.append(loc)
    if "\ufffd" in counts:
        kind, warning = "缺失字符", "检测到缺字，回归系数和公式需对照原件。"
    elif set(counts) <= MARKS:
        kind, warning = "项目符号或勾选框", "提取文字中存在特殊符号，表格勾选状态与列表层级应查原件。"
    else:
        kind, warning = "数学或排版符号", "特殊字体可能使公式或表格错位，禁止直接按提取结果计算。"
    return dict(kind=kind, warning=warning, locations=locations, count=sum(counts.values()))


def flag_risks(documents):
    for doc in documents:
        if doc["content_kind"] != "extracted":
            continue
        scan = SCANS.get(doc["body_provenance"].get("original_sha256"))
        if scan:
            kind, warning, pages = scan
            risk = dict(kind=kind, warning=warning, locations=[f"页 {i}" for i in pages])
            doc["evidence_restricted"] = True
        else:
            risk = _inspect(doc["body"])
        if risk:
            doc["extraction_risk"] = risk
            doc["extraction_note"] = risk["warning"] + " " + doc["extraction_note"]
