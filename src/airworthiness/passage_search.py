"""Find overlapping Chinese phrases in real paragraphs. The SQLite index is disposable."""
from collections import Counter, defaultdict
import re
import sqlite3

from . import catalog


def install(conn):
    try:
        conn.execute("""CREATE VIRTUAL TABLE passage_search USING fts5(
                     normalized, tokenize='trigram', content='passages', content_rowid='rowid')""")
    except sqlite3.OperationalError as exc:
        if "no such module" in str(exc) or "no such tokenizer" in str(exc):
            return  # Older SQLite installations retain exact term navigation.
        raise
    conn.execute("INSERT INTO passage_search(rowid, normalized) SELECT rowid, normalized FROM passages")


_SKIP = set("什么 哪些 怎么 为了 时候 能不 不能 有没有 哪里 是否 已经 哪个 哪条 如何 一起 关于 直接 一下 原文 要求 资料 规定 原话 需要 应该 哪种 里面 适航 程序 可以 告诉 来说 用什么 哪份 能够 问题 还是 文件 怎么样 具体 相关".split())


def _grams(query):
    # Only Han runs enter MATCH. Exclude operators, arbitrary punctuation and chapter headings.
    q = re.sub(r"第[一二三四五六七八九1-9]章", " ", query)
    # A chapter or domain preamble often repeats a running title. Prefer
    # the substantive question after it when it stands on its own.
    main = re.split(r"(?:里|中|方面|部分)[,，]", q, maxsplit=1)
    if len(main) == 2 and len(main[1]) >= 9:
        q = main[1]
    q = re.sub(r"什么情况下|在何种情况下|怎么才能|帮我定位|国家标准|行业标准|标准条款|检索本馆|提供原文|查找资料", " ", q)
    # Category names occur in hundreds of running titles. The document ranker
    # already considers them, while paragraphs should match the requested issue.
    topic = re.sub(r"运输类飞机|正常类飞机|(?:正常类|运输类)?旋翼航空器|民用航空产品和零部件", "", q)
    if len(topic) >= 8:
        q = topic
    runs = re.findall(r"[\u3400-\u9fff]{2,}", q)
    return sorted({word[i:i+n] for word in runs for n in (2, 3)
                   for i in range(len(word)-n+1) if word[i:i+n] not in _SKIP and word[i] not in "的是里和"})


def _evidence(raw, grams):
    # Score a local window. Adjacent hits are merged so a long phrase can
    # neither dominate by repetition nor match words on two different pages.
    seen = []
    for word in grams:
        pos = raw.find(word)
        for _ in range(6):
            if pos < 0:
                break
            seen.append((word, pos))
            pos = raw.find(word, pos + 1)
    if not seen:
        return 0, []
    best = (0, [])
    for start in sorted({n for _, n in seen}):
        window = [(w, n) for w, n in seen if start-36 <= n <= start+48]
        spans = []
        for word, pos in sorted(window, key=lambda item: item[1]):
            end = pos + len(word)
            if spans and pos < spans[-1][1]:
                spans[-1][1] = max(end, spans[-1][1])
            else:
                spans.append([pos, end])
        hits = list(dict.fromkeys(raw[i:j] for i, j in spans))
        # Count each query bigram once even if it appears in multiple spans.
        score = len({h[i:i+2] for h in hits for i in range(len(h)-1)}) + min(4, len(hits))
        score += sum(1 for h in hits if len(h) >= 4 and not any(h != k and h in k for k in hits))
        if score > best[0]:
            best = (score, hits)
    return best


def search(path, q, candidates):
    grams = _grams(q)
    terms = [g for g in grams if len(g) == 3]
    if not terms or not candidates:
        return {}
    keys = set(candidates.values())
    with catalog.connect(path) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='passage_search'").fetchone():
            return {}
        sql = """SELECT p.body_key, p.anchor, p.clause, p.page, p.attachment, p.quote, p.normalized, f.rank
            FROM passage_search f JOIN passages p ON f.rowid=p.rowid
            WHERE passage_search MATCH ? ORDER BY f.rank, f.rowid LIMIT 900"""
        rows = db.execute(sql, (" OR ".join(terms[:64]),))
        matches = defaultdict(list)
        for key, anchor, clause, page, attachment, raw, text, rank in rows:
            if (key not in keys or "......" in text or "……" in text or not anchor.startswith("paragraph-")
                    or "......" in raw or re.search(r"[\ufffd\ue000-\uf8ff]", raw)):
                continue
            coverage, hits = _evidence(text, grams)
            if coverage < 4 or not any(len(w) >= 3 for w in hits):
                continue
            value = coverage * 4 + min(10, -rank / 5)
            # Overlapping PDF blocks often repeat the last sentence without
            # its beginning. Favor the hit with a complete preceding sentence.
            first = min(text.find(hit) for hit in hits)
            if first > 0 and re.search("[。？！]", text[max(0, first-48):first]):
                value += 3
            if len(text) > 140 and first < 3:
                value -= 3
            if len(text) >= 15:
                value += 2
            if re.search(r"是指|^[^:]{2,14}:|应当|必须|应按", text):
                value += 2
            matches[key].append((value, anchor, clause, page, attachment, raw, "", hits))
    return {k: max(v, key=lambda row: row[0]) for k, v in matches.items()}


def focused(passages, query, article=""):
    """Search within a named file. Preserve heading vs. reference vs. paragraph."""
    grams = _grams(query)
    if not grams and not article:
        return None
    clause_id = "clause-" + article.replace(".", "-") if article else ""
    direct = bool(article and any(p[0] == clause_id for p in passages))
    literal = re.compile("第" + re.escape(article) + "条") if article else None
    best = None
    dates = re.findall(r"\d{4}年\d{1,2}月\d{1,2}日", query)
    options, frequencies = [], Counter()
    for i, (anchor, clause, page, att, raw, text) in enumerate(passages):
        if not anchor.startswith(("paragraph-", "clause-")) or re.search(r"\.{6}|…{3}|[\ufffd\ue000-\uf8ff]", text):
            continue
        previous = passages[i-1] if i else None
        same_page = previous and previous[2:4] == (page, att) and previous[1] == clause
        if direct and clause != clause_id:
            continue
        marker = bool(literal and literal.search(text))
        after_heading = (literal and same_page and len(previous[-1]) <= 42
                         and literal.match(previous[-1]))
        if article and not (direct or marker or after_heading):
            continue
        coverage, hits = _evidence(text, grams)
        if not article and (coverage < 4 or not any(len(w) >= 3 for w in hits) and coverage < 8):
            continue
        value = coverage * 4 + (20 if article else 0)
        if anchor.startswith("clause-") and not article:
            value += 7
        if re.match(r"^\d+(?:\.\d+)+[^\d.]", text) and 8 <= len(text) <= 48:
            value += 10
        if same_page and clause and len(previous[-1]) < 80 and len(text) < 90:
            # A printed line may begin in the previous paragraph. Never join
            # original bytes or attach an invented article to such a line.
            combined, _ = _evidence(previous[-1] + text, grams)
            value += min(18, max(0, combined - coverage) * 3)
        if marker:
            hits.append(literal.search(text)[0])
        if after_heading:
            value += 5
        for date in dates:
            if date in text:
                value += 20
                hits.append(date)
        label = "正文提及该条号" if marker and not direct else ""
        features = {h[j:j+2] for h in hits for j in range(len(h)-1)}
        frequencies.update(features)
        options.append((features, (value, anchor, clause, page, att, raw, label, hits)))
    for features, candidate in options:
        # Repeated titles and stock phrases provide less discrimination than
        # a combination of rare words in a single passage of the same file.
        rare = sum(1 / frequencies[w] for w in sorted(features))
        value = candidate[0] + min(24, 4 * rare)
        if best is None or value > best[0]:
            best = (value, *candidate[1:])
    return best
