"""Evaluate the question navigator against the frozen locator set. No network by default."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import hashlib
import math
from pathlib import Path
import statistics
import sys
import time
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from airworthiness import catalog
from airworthiness.app import create_app
from airworthiness.graph_export import approved_graph_payload
from airworthiness.navigation_index import compact
from airworthiness.question_model import QuestionModel


def verify_links(client, items, documents):
    """Re-open the document API and the PDF route independently of the navigation index."""
    ids, files, pdfs = {}, {}, {}
    for row in items:
        sid = row["source_id"]
        target = urlsplit(row["url"])
        path = target.path + "?" + target.query
        if path not in files:
            page = client.get(path)
            files[path] = page.status_code == 200 and b"hall.js" in page.data
        if sid not in ids:
            response = client.get("/api/documents/" + sid)
            assert response.status_code == 200, sid
            ids[sid] = response.json["html"]
        doc = documents[sid]
        assert parse_qs(target.query) == {"source": [sid]} and files[path]
        assert target.path == "/chapters/" + doc["chapter_id"] and not target.netloc
        assert row["document_code"] == doc["document_code"]
        assert doc["document_status"] == "effective" and not doc.get("evidence_restricted")
        assert doc["content_kind"] in ("fulltext", "extracted")
        if row["locator"]:
            assert target.fragment == "reading-" + row["locator"]
            assert 'id="' + row["locator"] + '"' in ids[sid], sid
            assert row["quote"] and row["quote"] in doc["body"], sid
        else:
            assert not target.fragment and not row["quote"]
        if row["pdf_url"]:
            url = row["pdf_url"].split("#")[0]
            if url not in pdfs:
                with client.get(url) as response:
                    assert response.status_code == 200 and response.data.startswith(b"%PDF-"), sid
                    pdfs[url] = True
    return {"links": len(items), "distinct_sources": len(ids), "distinct_pdf_links": len(pdfs),
            "anchored": sum(bool(i["locator"]) for i in items), "broken": 0}


def match(row, chapter, code, fragment):
    if (row["chapter_id"], row["document_code"]) != (chapter, code):
        return False
    return row["locator"] == fragment if fragment.startswith("clause-") else compact(fragment) in compact(row["quote"])


SUITES = {
    "evaluation": ("navigation-evaluation.json", 30, 10),
    "holdout": ("navigation-holdout.json", 7, 3),
    "challenge": ("navigation-independent-v1.json", 10, 4),
    "detailed": ("navigation-independent-v2.json", 10, 4),
    "independent": ("navigation-independent-v3.json", 10, 4),
    "acceptance": ("navigation-acceptance.json", 30, 10),
    "blind": ("fresh-blind.json", 30, 10),
}


def _questions(root, suite):
    filename, positives, negatives = SUITES[suite]
    folder = root / (".cache/phase6" if suite == "blind" else "data")
    raw = (folder / filename).read_bytes()
    questions = json.loads(raw.decode("utf-8-sig"))
    if suite == "blind":
        used = set()
        for other, (name, _, _) in SUITES.items():
            if other != "blind":
                existing = json.loads((root / "data" / name).read_text("utf-8"))
                used.update(compact(q[0]) for q in existing["positives"] + existing["negatives"])
        fresh = {compact(q[0]) for q in questions["positives"] + questions["negatives"]}
        if fresh & used or len(fresh) != positives + negatives:
            raise ValueError("留出题与既有题或同批题重复，不能视为新题。")
        questions["version"] = "phase6-blind"
    return questions, hashlib.sha256(raw).hexdigest()


def evaluate(root, live=False, suite="evaluation"):
    if live and suite != "evaluation":
        raise ValueError("补充题和验收题禁止外发。")
    _, positives, negatives = SUITES[suite]
    questions, digest = _questions(root, suite)
    assert (len(questions["positives"]), len(questions["negatives"])) == (positives, negatives)
    assert all(len(item) == 4 for item in questions["positives"])
    assert all(len(item) == 2 for item in questions["negatives"])
    assert len({item[0] for item in questions["positives"] + questions["negatives"]}) == positives + negatives
    n_pos = len(questions["positives"])
    model = QuestionModel(env={})
    app = create_app({"TESTING": True, "DATA_ROOT": root, "DATABASE": root / ".cache/library.sqlite3",
                      "QUESTION_MODEL": model})
    database = app.config["DATABASE"]
    client = app.test_client()
    navigator = app.extensions["question_navigator"]
    documents = navigator.index.load()[0]
    stats = {"case_set": questions["version"], "question_sha256": digest, "catalog_signature": catalog.input_fingerprint(root),
             "time": datetime.now(timezone.utc).isoformat(), "results": {},
             "formal_export": {key: len(v) for key, v in approved_graph_payload(database).items()}}
    cases = questions["positives"] + questions["negatives"]
    methods = {"local": model, "mock": QuestionModel(env={"AIRWORTHINESS_NAV_MODE": "mock"})}
    if suite != "evaluation":
        methods = {"local": model}
    elif live:
        real = QuestionModel()
        if not real.available:
            raise SystemExit("未启用受限真实接口。请先轮换密钥、配置额度与外发许可。")
        methods["deepseek"] = real
    ordinary, recommendations = [], []
    for case in questions["positives"]:
        top = catalog.resources(database, q=case[0], page_size=3)["items"]
        ordinary.append(any((i["chapter_id"], i["document_code"]) == tuple(case[1:3]) for i in top))
    stats["literal_full_question_document_hits"] = sum(ordinary)
    for kind, adapter in methods.items():
        navigator.model = adapter
        results, times, sent = [], [], []
        for n, case in enumerate(cases, 1):
            q, positive = case[0], len(case) == 4
            if kind == "deepseek" and adapter.available:
                # Allow for rate limits without including the pause in measured retrieval latency.
                if len(sent) >= 10:
                    time.sleep(max(0, sent[-10] + 60.25 - time.monotonic()))
                sent.append(time.monotonic())
            start = time.perf_counter()
            response = client.post("/api/navigation", json={"question": q, "allow_external": kind == "deepseek"})
            times.append((time.perf_counter() - start) * 1000)
            assert response.status_code == 200, (n, response.status_code)
            answer = response.json
            found = answer["items"]
            assert len(found) <= 3 and answer["navigation_only"] and all(i["navigation_only"] for i in found)
            recommendations.extend(found)
            rank = next((j for j, i in enumerate(found, 1) if positive and match(i, *case[1:])), None)
            results.append({"id": n, "question": q, "expected": case[1:], "ok": bool(rank) if positive else not found,
                            "rank": rank, "mode": answer["mode"], "message": answer["message"],
                            "candidates": [{k: row[k] for k in ("source_id", "document_code", "locator", "url")}
                                           for row in found]})
        stats["results"][kind] = dict(hits=sum(i["ok"] for i in results[:n_pos]),
                                      top1=sum(i["rank"] == 1 for i in results[:n_pos]),
                                      false_positives=sum(not i["ok"] for i in results[n_pos:]),
                                      median_ms=round(statistics.median(times), 1),
                                      p95_ms=round(sorted(times)[math.ceil(.95 * len(times)) - 1], 1),
                                      modes=dict(Counter(r["mode"] for r in results)), rows=results)
    stats["links"] = verify_links(client, recommendations, documents)
    stats["links"]["local_recommendations"] = sum(len(row["candidates"]) for row in stats["results"]["local"]["rows"])
    return stats


def report(stats):
    v = stats["results"]["local"]
    links = stats["links"]
    text = [
        "# 九章问题导航 · 工程评测", "",
        f"评测版本 {stats['case_set']}，共 30 道定位题和 10 道拒答题。题库由项目资料构造，前 10 道供负责人优先确认。",
        "本轮用同一题集改进过排序，成绩只反映回归表现。尚无独立用户盲测或专业签审。", "",
        "| 方式 | 首位命中 / 30 | 前三命中 / 30 | 误荐 / 10 | 中位响应 | 第 95 百分位 |",
        "|---|---:|---:|---:|---:|---:|"]
    for name, data in stats["results"].items():
        label = {"local": "本机导航", "mock": "模拟改写接口", "deepseek": "外发试验（含回退）"}[name]
        text.append(f"| {label} | {data['top1']} | {data['hits']} | {data['false_positives']} | {data['median_ms']} ms | {data['p95_ms']} ms |")
    text += ["", f"将整句原样输入现有字面搜索，前三条中出现目标文件的题数为 {stats['literal_full_question_document_hits']}/30。该对照只检查文件，未测人工拆词后的表现。",
             "导航题要求章节、文号和条款锚点或预设片段同时命中。反例按返回任何候选即失败计分。未获批准的候选仅供回读，不作为专业结论。",
             f"本机共返回 {links['local_recommendations']} 条候选。各模式合计检查 {links['links']} 次站内阅读链接，"
             f"其中 {links['anchored']} 次精确定位。检查 {links['distinct_pdf_links']} 个不同本机 PDF 地址，失效 {links['broken']} 个。未检查外部官网可用性。", "",
             "模拟改写只验证结构化回包与检索接口，不代表真实模型性能。计时为本机预热后的 Flask 测试客户端，包含资料变化检测。"]
    if "deepseek" not in stats["results"]:
        text.append("真实 DeepSeek 未调用。Dify 同题实测待具备隔离实例及可用索引后进行。")
    else:
        text.append("真实调用及回退按实际方式计数 " + json.dumps(stats["results"]["deepseek"]["modes"], ensure_ascii=False))
    text += ["", "## 本机逐题结果", "", "| 编号 | 问题 | 预期定位或拒绝原因 | 命中顺位 |", "|---:|---|---|---|"]
    rounds = {
        "phase6-independent-v1": ("第一组", "定位 3/10，误荐 1/4"),
        "phase6-independent-v2": ("第二组", "定位 0/10，误荐 0/4"),
        "phase6-independent-v3": ("第三组", "定位 8/10，误荐 1/4"),
    }
    if stats["case_set"] in rounds:
        group, baseline = rounds[stats["case_set"]]
        text = [
            f"# 第六阶段 · {group}回归题", "",
            f"初测{baseline}。已用于查错，本轮仅用于回归比较。",
            f"首位命中 {v['top1']}/10，前三命中 {v['hits']}/10，无依据误荐 {v['false_positives']}/4。",
            f"检查 {links['links']} 次站内链接，失效 {links['broken']} 次。",
            "", *text[-2:]]
    if stats["case_set"] in ("phase6-final", "phase6-blind"):
        passed = v["hits"] >= 27 and not v["false_positives"] and not links["broken"]
        status = "达到工程目标" if passed else "未达到工程目标"
        text = [
            "# 第六阶段 · 检索与拒答同题复测", "",
            "首次独立验收命中 22/30、误荐 5/10。以下为修复后的同题复测，不能计作新的独立验收。",
            f"**{status}**。待真实用户和专业人员复核。",
            f"本机首位命中 {v['top1']}/30，前三命中 {v['hits']}/30，无依据误荐 {v['false_positives']}/10。"
            f"原有整句搜索前三项命中目标文件 {stats['literal_full_question_document_hits']}/30。",
            "验收要求前三命中至少 27/30，反例误荐 0/10。按章节、文号及条款或指定短引同时匹配计分，"
            "相同文号跨章重复收录仍按题目指定章节判定。反例只要返回候选即算误荐。",
            f"检查 {links['links']} 次站内链接、{links['distinct_pdf_links']} 个不同本机 PDF 地址，失效 {links['broken']} 次。"
            "未发起真实模型请求，不代表专业签审或可以开放问答。",
            "", *text[-2:]]
        if stats["case_set"] == "phase6-blind":
            text[0] = "# 第六阶段 · 检索冻结后的新题独立评测"
            text[2] = "本机评测，未调用外部模型。题目指纹 " + stats["question_sha256"]
    if stats["case_set"] == "independent-v1":
        text = [
            "# 九章问题导航 · 独立补充题", "",
            "第五阶段首次独立评测定位命中 4/7。第六阶段已用这批题排查错误，本次只作为回归测试。",
            f"本机首位命中 {v['top1']}/7，前三位命中 {v['hits']}/7，误荐 {v['false_positives']}/3。原样全文搜索前三位命中文件 {stats['literal_full_question_document_hits']}/7。",
            f"核验 {links['links']} 次站内阅读链接，失效 {links['broken']} 个。严格按章节、文号和锚点或短引同时匹配计分。",
            "", *text[-2:]]
    for item in v["rows"]:
        expected = " / ".join(item["expected"])
        status = item["rank"] or ("已拦截" if item["ok"] else "需复查")
        if item["rank"]:
            url = item["candidates"][item["rank"] - 1]["url"]
            status = f"[第 {status} 位](http://127.0.0.1:5000{url})"
        text.append(f'| {item["id"]} | {item["question"]} | {expected} | {status} |')
    return "\n".join(text) + "\n"


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("评测需要启用校验，请移除 Python 优化选项。")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / ".cache/phase5")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--allow-live-benchmark", action="store_true",
                       help="允许将固定评测问题提交给已授权的 DeepSeek 接口，可能产生费用。")
    for name in SUITES:
        if name != "evaluation":
            group.add_argument("--" + name, action="store_const", dest="suite", const=name, help=SUITES[name][0])
    args = parser.parse_args()
    stem = args.suite or "evaluation"
    metrics = evaluate(ROOT, args.allow_live_benchmark, stem)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / (stem + ".json")).write_text(json.dumps(metrics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (args.output / (stem + ".md")).write_text(report(metrics), encoding="utf-8")
    for name, row in metrics["results"].items():
        print(name, {k: v for k, v in row.items() if k != "rows"})
    print(metrics["links"], metrics["formal_export"])
    threshold = math.ceil(SUITES[stem][1] * 0.9)
    failed = any(v["hits"] < threshold or v["false_positives"]
                 for v in metrics["results"].values())
    raise SystemExit(int(failed))
