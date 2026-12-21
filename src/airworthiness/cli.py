"""Reproducible catalog build, validation, report and local serving commands."""
import argparse
import json
from pathlib import Path

from . import catalog
from .config import project_root
from .release import check_catalog
from .access_notes import enrich_access_notes


def markdown_report(report):
    totals = report["totals"]
    lines = ["# 九章资源质量报告", "", f"生成时间：{report['generated_at']}", "", f"来源登记：{totals['sources']} 条；章节：{totals['chapters']}。跨章重复引用保留来源编号，因此该数字不等于独立法规数量。", "", "所有自动采集结果仍需专业复核。提取正文不等于表格、公式和版式已核验完整。", "", "| 章节 | 登记数 | 网页正文 | 提取正文 | 摘录 | 状态信息 |", "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for chapter in report["chapters"]:
        lines.append(f"| {chapter['id']} {chapter['title']} | {chapter['count']} | {chapter['fulltext_count']} | {chapter['extracted_count']} | {chapter['excerpt_count']} | {chapter['metadata_count']} |")
    metrics = report.get("metrics")
    if metrics:
        lines += ["", "## 正文、术语与审核", "",
                  f"可读 {metrics['readable']} 条，按相同正文去重为 {metrics['unique_bodies']} 份。台账有效且可读 {metrics['effective_readable']} 条，专业审核通过 {metrics['approved_sources']} 条。",
                  f"术语命中 {metrics['term_hits']}/{metrics['terms']}。命中仅供定位，不表示释义正确。待核绑定 {metrics['stale_bindings']} 条。",
                  f"台账废止 {metrics['abolished']} 条，效力未确认 {metrics['unknown']} 条。含特殊字符或已知识别缺陷的不同文本 {metrics['ocr_risks']} 份。"]
    lines += ["", "## 待补全文", ""]
    for gap in report["gaps"]:
        reason = gap["reason"].replace("\n", " ")
        lines.append(f"- {gap['source_id']} {gap['title']}：{reason} [官方来源]({gap['url']})")
    if not report["gaps"]:
        lines.append("无仅摘要或状态信息条目；正文完整性和专业含义仍需审核。")
    lines += ["", "## 元数据待核事项", ""]
    for issue in report["issues"]:
        lines.append(f"- {issue['source_id']}：{issue['message']}")
    if not report["issues"]:
        lines.append("未发现自动校验可识别的元数据问题。")
    lines += ["", "## 已处理提示（保留原记录）", "", "以下仅表示字段核对或差异解释完成，不是专业审核通过。", ""]
    resolutions = dict(corrected="字段已纠正", explained="差异已解释", confirmed="已确认")
    for issue in report.get("resolved_issues", []):
        resolution = issue.get('resolution', '详见字段核对记录')
        lines.append(f"- {issue['source_id']}：{issue['message']}；处理：{resolutions.get(resolution, resolution)}。")
        for evidence in issue.get("evidence", []):
            for url in evidence.get("evidence_url", []):
                lines.append(f"  - [官方证据]({url})")
    lines += ["", "## 提取风险抽查", "",
              "按正文分组。页码指 PDF 物理页，无可靠页码时标注清洗后正文行号。疑似项目符号不等同于识别错误。",
              "", "| 关联登记 | 风险 | 位置 |", "| --- | --- | --- |"]
    grouped = {}
    for item in report.get("extraction_risks", []):
        grouped.setdefault(item["body_sha256"], []).append(item)
    for items in grouped.values():
        risk = items[0]
        locations = "、".join(risk["locations"][:8])
        if len(risk["locations"]) > 8:
            locations += f" 等 {len(risk['locations'])} 处，详见 JSON"
        lines.append(f"| {', '.join(r['source_id'] for r in items)} | {risk['kind']} | {locations} |")
    lines += ["", "## 复核入口", "", "[标准访问核对](standards-access.md) · [原件与识别风险](extraction-review.md) · [第一章审批试点](ch01-knowledge-review.md)", ""]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="九章适航法规资源大厅")
    parser.add_argument("command", choices=["build", "validate", "report", "serve"])
    parser.add_argument("--database", type=Path)
    parser.add_argument("--output", type=Path, help="report: Markdown 文件；同时输出同名 JSON")
    args = parser.parse_args(argv)
    root = project_root()
    database = args.database or root / ".cache/library.sqlite3"
    if args.command == "serve":
        from .app import main as serve
        serve()
        return 0
    if args.command == "validate":
        try:
            catalog.build_catalog(root, database)
            report = catalog.quality(database)
            failures = check_catalog(root, database, report)
        except (OSError, ValueError, KeyError) as exc:
            print(json.dumps({"errors": [str(exc)]}, ensure_ascii=False))
            return 1
        print(json.dumps({"sources": report["totals"]["sources"], "metrics": report["metrics"],
                          "errors": failures, "issues": report["issues"]}, ensure_ascii=False, indent=2))
        return int(bool(failures))
    if args.command == "build":
        print(json.dumps(catalog.build_catalog(root, database), ensure_ascii=False, indent=2))
        return 0
    catalog.ensure_catalog(root, database)
    report = catalog.quality(database)
    enrich_access_notes(root, report['gaps'])
    output = args.output or root / "docs/data-quality-report.md"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(markdown_report(report), encoding="utf-8", newline="\n")
    output.with_suffix(".json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"报告：{output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
