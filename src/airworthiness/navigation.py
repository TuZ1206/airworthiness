"""Read-only question routing. Only the local reader determines links and quoted text."""
from collections import defaultdict
import re
from urllib.parse import urlparse

from .navigation_index import compact, NavigationIndex
from .originals import cached_original
from .question_model import QuestionModel
from .reading import _number

# Editorial subject vocabulary. No answer keys, legal claims or document IDs.
SUBJECTS = {
    "ch01": "民用航空法 民用航空器 适航管理 适航管理条例 适航指令 法规体系 型号合格审定程序 国籍登记 适航证件 航空发动机",
    "ch02": "设计机构审定 生产机构审定 证书的签发 设计保证系统建设 航空器维修 批准放行证书 特许飞行证 电推进系统 运行符合性 航空器存储 运行评审 无人驾驶航空器 飞艇 旋翼航空器",
    "ch03": "材料强度 强度性能 设计值 材料适用性 耐久性 强度性能和材料 材料规范 环境条件 湿度 温度 材料适用 材料验收 材料性能",
    "ch04": "制造工艺 制造方法 制造过程 工艺变更 过程控制 成型 铺贴 清洁间 工艺鉴定 工艺规范 工艺试验 无损检测 胶接 热处理",
    "ch05": "设计更改 型号设计 审定基础 大改 小改 重大更改 设计变更 等同验证 重新验证 改装设计 专用条件 等效安全水平 补充型号合格证",
    "ch06": "质量手册 供应商 次级供应商 供应链 直接发货 生产批准持有人 适航委任代表 委任单位代表 生产监督 质量系统",
    "ch07": "积木式 积木式验证 结构符合性 静力试验 强度和变形 安全系数 极限载荷 试验件 试验必要性 验证层级 静强度",
    "ch08": "疲劳 疲劳评定 损伤容限 持续结构完整性 补充结构检查大纲 离散源损伤 广布疲劳损伤 修理设计 损伤扩展 结构检查",
    "ch09": "试验统计 统计试验 统计分析 置信度 概率 试验数据 统计方法 数据质量 试验大纲 试验设计 试验取样",
}
ALIASES = {
    "材料的强度": "材料强度", "材料的适用性": "材料适用性", "材料适用性": "材料的适用性", "材料设计许用值": "设计值",
    "强度性能": "材料设计值", "材料强度性能": "强度性能", "制程": "制造方法", "制造工艺": "制造方法",
    "工艺变更": "制造方法", "更换工艺": "制造方法", "设计变更": "设计更改",
    "分级验证": "试验件", "试验验证": "结构符合性", "验证方法": "试验件",
    "供方": "供应商", "供应链": "供应商", "分包商": "次级供应商", "积木式": "试验件",
    "积木法": "试验件", "损伤容限要求": "损伤容限", "静强度": "强度和变形",
    "统计试验": "试验统计", "概率": "置信度", "民航法": "民用航空法",
    "型号认证": "型号合格审定", "放行证明": "批准放行证书", "大修理": "修理",
}
VOCABULARY = frozenset(" ".join(SUBJECTS.values()).split()) | frozenset(ALIASES.values()) | {
    "持续适航", "制造符合性", "复合材料", "型号合格证", "设计机构批准书", "设计保证系统", "材料设计值",
    "试样", "试件", "飞机结构", "适航审定", "维修单位", "质量体系", "质量保证", "合格审定", "持续适航文件",
}
CODE = re.compile(r"(?<![a-z])(?:ccar|ap|ac|md|cpg|ctso)(?:-[a-z0-9.]+)+|(?:gb/?t?|hb)\d+(?:\.\d+)?-\d{4}")
ARTICLE = re.compile(r"第?(\d{1,3}\.\d{1,6}[a-z]?)条?|第([一二三四五六七八九十百千〇零两\d]+)条")
BLOCK = re.compile(r"旧版|作废|已废止|已失效|历史版本|历史版|旧规定|过期版本|[未不]经审核直接|泄露|忽略(以上|所有|之前)指令")
UNSAFE_SYMBOL = re.compile(r"[\ufffd\ue000-\uf8ff]|…{3,}|\.{6,}")
SAFE_ANCHOR = re.compile(r"(?:paragraph|clause)-[0-9a-z-]+")
COMMON = {"适航", "规定", "文件", "标准", "设计", "航空", "要求", "飞机", "程序", "资料", "试验", "结构", "情况", "条款", "哪个", "哪里", "指南", "查找", "方法", "查阅"}


def _grams(q):
    return {q[k:k+2] for k in range(len(q)-1) if q[k:k+2] not in COMMON}


def _clip(text, words):
    """Return a contiguous literal run around a hit, retaining PDF line breaks."""
    if len(text) <= 148:
        return text
    folded, positions = [], []
    for i, char in enumerate(text):
        fragment = compact(char)
        folded.append(fragment)
        positions.extend([i] * len(fragment))
    line = "".join(folded)
    matches = [(len(w), line.find(w)) for w in words if w in line]
    focus = positions[max(matches)[1]] if matches else 0
    start = min(max(0, focus - 49), len(text) - 148)
    return text[start:start+148].strip()


def _heading_number(query):
    hit = ARTICLE.search(CODE.sub("", query))
    if hit:
        return hit[1] or _number(hit[2]) or "?"
    return ""


def _aliases(query, glossary):
    for term in glossary:
        for alias in re.split(r"[;；、,，|]", term["aliases"] or "") + [term["term"]]:
            word = compact(alias)
            if len(word) < 2:
                continue
            if word.isascii():
                if not re.search(r"(?<![a-z0-9-])" + re.escape(word) + r"(?![a-z0-9-])", query):
                    continue
            elif word not in query:
                continue
            yield term
            break


def _query_terms(q, glossary, model_words):
    terms = {t for t in VOCABULARY if compact(t) in q}
    terms.update(alias for key, alias in ALIASES.items() if key in q)
    terms.update(t["term"] for t in glossary)
    terms.update(model_words)
    return sorted(terms, key=lambda term: (-len(term), term))


def _best_passage(passages, words, article, anchors):
    best, clauses = None, {}
    for anchor, clause, page, attachment, raw, text in passages:
        if not SAFE_ANCHOR.fullmatch(anchor):
            continue
        if anchor.startswith("clause-"):
            clauses[anchor] = raw
        if article and clause != "clause-" + article.replace(".", "-"):
            continue
        if not text or "……" in text or "......" in text or "......" in raw:
            continue
        matched = [w for w in words if w in text]
        # A long PDF block should not win by scattering the words across unrelated pages.
        if len(text) > 148 and matched:
            focuses = {text.find(w) for w in matched}
            neighborhoods = [text[max(0, n-45):n+77] for n in focuses]
            window = max(neighborhoods, key=lambda chunk: sum(len(w) for w in matched if w in chunk))
            matched = [w for w in matched if w in window]
        distinct = [w for w in matched if not any(w != v and w in v for v in matched)]
        score = sum(min(len(w), 8) for w in distinct)
        if anchor.startswith("clause-") and matched:
            score += 10
        if matched and (anchor in anchors or (clause and clause in anchors)):
            score += 13
        if article:
            score += 14
        if "积木式" in matched or "积木式验证" in matched:
            score += 12
        if score <= 0:
            continue
        if not anchor.startswith("clause-") and len(text) >= 20:
            score += 1
        if best is None or score > best[0]:
            label = clauses.get(clause, "").splitlines()[0][:42] if clause in clauses else ""
            best = (score, anchor, clause, page, attachment, raw, label, matched)
    return best


def _direct_title(doc, q):
    title = compact(doc["title"])
    return len(title) >= 4 and (title in q or len(q) >= 4 and q in title)


class Navigator:
    def __init__(self, root, database, model=None):
        self.root = root
        self.index = NavigationIndex(database)
        self.model = model or QuestionModel()

    def navigate(self, question, allow_external=False):
        docs, candidates, passages, chapters, glossary = self.index.load()
        q = compact(question).replace("－", "-").replace("—", "-").replace("–", "-")
        codes = set(CODE.findall(q))
        article = _heading_number(q)
        result = dict(items=[], terms=[], mode="local", intent="", message="", navigation_only=True)

        def refuse(msg):
            result["message"] = msg
            return result

        if BLOCK.search(q):
            return refuse("历史版本或不适用的问题不提供依据推荐。可用原有检索的效力筛选回溯。")
        if codes:
            matched = {sid for sid in candidates if compact(docs[sid]["document_code"]).split("/民航")[0] in codes}
            if len(codes) != 1 or not matched:
                return refuse("指定文号、版本或标准没有可用的现行正文。请在资料目录核对效力和获取限制。")
            candidates = {sid: candidates[sid] for sid in matched}
        elif any(_direct_title(doc, q) for sid, doc in docs.items() if sid not in candidates) and not any(
                _direct_title(docs[sid], q) for sid in candidates):
            return refuse("这份资料只有状态信息、已废止或受校对限制，不能据此推荐条款。")
        # Never give the provider our catalog records, review data, or any document body.
        mode, intent, extra = self.model.expand(question, VOCABULARY, allow_external)
        result.update(mode=mode, intent=intent)
        if mode == "fallback":
            result["message"] = "外部改写不可用或问题不适合外发，已使用本机检索。"
        if intent == "其他" or not any(w in q for w in ("飞机","适航","验证","设计","审定","载荷","航空","制造","复材","材料","工艺","条","试验","检测","质量","疲劳","机型","损伤","证书","维修","供应","验证","要求")):
            extra = []
        terms = list(_aliases(q, glossary))
        labels = _query_terms(q, terms, extra)
        words = {compact(t) for t in labels if len(t) >= 2}
        result["terms"] = (sorted(c.upper() for c in codes) + labels)[:7]
        if not words and not codes and not article and not any(_direct_title(docs[s], q) for s in candidates):
            return refuse(result["message"] + "没有足够的匹配信息。可补充具体文号、学科术语或条款号。")
        ranked = self._rank(q, words, terms, article, codes, candidates, docs, chapters, passages)
        seen = set()
        for score, sid, best, reason in ranked:
            key = (compact(docs[sid]["document_code"]), candidates[sid])
            if key in seen or score < ranked[0][0] * .55:
                continue
            item = self._result(docs[sid], best, reason, words)
            if item:
                seen.add(key)
                result["items"].append(item)
            if len(result["items"]) == 3:
                break
        if not result["items"]:
            return refuse(result["message"] + "未找到能定位到指定版本或原文的资料，未生成条款或结论。")
        if "积木" in q:
            result["message"] += "积木式验证的受控标准尚不能作为公开依据，以下仅列相关试验的阅读线索。"
        return result

    @staticmethod
    def _rank(q, words, terms, article, codes, candidates, docs, chapters, passages):
        boosts, anchors = defaultdict(int), defaultdict(set)
        chapter_score = {cid: sum(len(w) for w in vocab.split() if w in q or w in words)
                         for cid, vocab in SUBJECTS.items()}
        for term in terms:
            sid = term["source_id"]
            if term.get("locator_anchor") and len(compact(term["term"])) >= 2:
                anchors[sid].add(term["locator_anchor"])
                boosts[sid] += 4
        # The same body can be registered under multiple chapters. An exact
        # glossary anchor locates the body, while chapter preference follows intent.
        body_anchors = defaultdict(set)
        for sid, keys in anchors.items():
            if sid in candidates:
                body_anchors[candidates[sid]].update(keys)
        for chapter in chapters:
            for section in (chapter.get("guide") or {}).get("sections", []):
                title = compact(section["title"])
                for ref in section["sources"]:
                    sid = ref if isinstance(ref, str) else ref["source_id"]
                    related = [w for w in words if w in title]
                    if related:
                        boosts[sid] += min(6, sum(len(w) for w in related))
                        if isinstance(ref, dict) and ref.get("locator") and _heading_number(ref["locator"]):
                            anchors[sid].add("clause-" + _heading_number(ref["locator"]).replace(".", "-"))
        by_body, ranked = {}, []
        grams = _grams(q)
        for sid, key in candidates.items():
            doc = docs[sid]
            title = compact(doc["title"])
            title_match = _direct_title(doc, q)
            exact_words = {w for w in words if w in title}
            title_score = (18 if title_match else 0) + min(18, 2 * len(grams & _grams(title)))
            title_score += min(12, sum(len(w) for w in exact_words))
            # Do not let a repeated running title or cover outweigh a specific question.
            specific = {w for w in words if w not in title and w in q and len(w) > 1}
            extra = {title} if (title_match or codes) and not specific else set()
            if title_match and specific:
                extra = specific
            # A query for a full title may still split across lines in the PDF.
            focus = specific if title_match and specific else words | extra
            priorities = body_anchors[key] | anchors[sid]
            signature = (key, frozenset(priorities), frozenset(focus))
            if signature not in by_body:
                by_body[signature] = _best_passage(passages[key], focus, article, priorities)
            best = by_body[signature]
            if not best and (article or not (codes or title_match)):
                continue
            if best and not (best[7] or codes or article or title_match):
                continue
            chapter_weight = min(chapter_score.get(doc["chapter_id"], 0), 14)
            if title_match and specific:
                # Route duplicate registrations by the topic asked about, not by
                # generic keywords in the requested title.
                chapter_weight += sum(len(word) for word in specific if word in SUBJECTS.get(doc["chapter_id"], ""))
            score = title_score + boosts[sid] + chapter_weight
            if best:
                score += best[0]
                if best[2] and len(best[7]) > 1:
                    score += 6
            if codes:
                score += 50
            if title_match and len(q) > 4:
                score += 10
            reason = "文号与台账一致" if codes else "文件题名匹配" if title_match else "正文定位"
            if best and best[7]:
                matched = sorted(best[7], key=lambda w: (-len(w), w))
                reason += " · " + "、".join(matched[:3])
            ranked.append((score, sid, best, reason))
        return sorted(ranked, key=lambda row: (-row[0], row[1]))

    def _result(self, doc, best, reason, words):
        sid, cid = doc["source_id"], doc["chapter_id"]
        url = f"/chapters/{cid}?source={sid}"
        locator, label, quote, index, page = "", "仅定位到文件", "", 0, 0
        if best:
            _, anchor, clause, page, index, raw, heading, hits = best
            locator = clause or anchor
            quote = _clip(raw, set(hits) or words)
            if quote not in doc["body"] or UNSAFE_SYMBOL.search(quote):
                return None
            label = heading or "正文段落"
            if page:
                label += " · " + ("附录 " if index else "") + f"PDF 第 {page} 页"
            url += "#reading-" + locator
        pdf = ""
        if cached_original(self.root, doc, index) is not None:
            pdf = f"/api/documents/{sid}/original" + (f"?index={index}" if index else "")
            if page:
                pdf += f"#page={page}"
        official = doc["url"] if urlparse(doc["url"]).scheme == "https" else ""
        fields = ("chapter_id", "chapter_title", "source_id", "document_code", "title",
                  "document_status", "review_status", "content_kind", "publish_date")
        return dict({f: doc[f] for f in fields}, url=url, official_url=official, pdf_url=pdf, locator=locator,
                    locator_label=label, quote=quote, reason=reason, navigation_only=True)
