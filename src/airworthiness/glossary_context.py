"""Curated related passages, independent of the literal term locator and sign-off."""
import hashlib
from typing import NamedTuple

from .review_evidence import approved_source, current_documents, current_ledger
from .review_workbench import _reader_context, _place_label


class Pointer(NamedTuple):
    term: str
    registration: str
    source: str
    code: str
    anchor: str
    quote: str
    note: str


# Whitespace and full-width forms in each quotation are intentional. A quote
# must be unique in the current body AND belong to the registered prose run.
POINTERS = {
    "CH01-T004": Pointer("CCAR", "CH01-S005", "CH01-S005", "CCAR-21-R5",
                         "paragraph-7a1deac4a2fd5ffe", "按《正常类飞机适航规定》\n（CCAR23）确定审定等级",
                         "这里以 CCAR23 为规章编号示例。具体要求须按相应规章和版本核对。"),
    "CH01-T008": Pointer("AP", "CH01-S017", "CH01-S006", "AP-21-11R2",
                         "paragraph-6f8bfd6aa068d8ff", "《批准放行证书的签发和管理程序》（AP-21-52）",
                         "此处列举一份 AP 程序文件。请核对程序版本和适用环节。"),
    "CH01-T011": Pointer("CTSO", "CH01-S012", "CH01-S012", "CCAR-37AA",
                         "paragraph-c82da1cd7dfb15de", "适用的ＣＴＳＯ号码",
                         "此处要求填写相应号码。技术标准规定的适用范围须另查原件。"),
    "CH01-T012": Pointer("CTSOA", "CH01-S012", "CH01-S005", "CCAR-21-R5",
                         "paragraph-2c9411232fc86a99", "即可向申请人颁发技术标准规定项目批准书",
                         "这里涉及项目批准书的颁发，申请条件和批准范围请回看完整程序。"),
    "CH02-T006": Pointer("AAC-038", "CH02-S035", "CH02-S003", "AP-21-52R1",
                         "paragraph-6e69f4592c2e7244", "《批准放行证书》（AAC-038 表格",
                         "此处标示表格编号，请核对证书用途、适用对象和签发条件。"),
    "CH02-T010": Pointer("BBA", "CH02-S059", "CH02-S053", "MD-AA-2018-01",
                         "paragraph-323ed2679a02b4c4", "疲劳损伤容限验证：积木式验证方法",
                         "文件针对美国航空产品认可事项，这一处列出审查关注点，不能外推为通用验证流程。"),
    "CH03-T001": Pointer("材料强度性能", "CH03-S001", "CH03-S001", "CCAR-25-R4",
                         "paragraph-d7ea786d02b311eb", "材料的强度性能必须以足够的材料试验为依据",
                         "请核对运输类飞机的材料标准、试验统计要求和设计值适用条件。"),
    "CH03-T003": Pointer("A基准", "CH03-S001", "CH03-S001", "CCAR-25-R4",
                         "paragraph-fc984caa2edf3c48", "则概率为99％，置\n信度95％。",
                         "原文给出单个元件失效情形的概率和置信度，未直接使用“A基准”这一名称。"),
    "CH03-T004": Pointer("B基准", "CH03-S001", "CH03-S001", "CCAR-25-R4",
                         "paragraph-fc984caa2edf3c48", "载元件的静不定结构，概率为90％，置信度95％。",
                         "原文给出载荷可安全重分配情形的概率和置信度，未直接使用“B基准”这一名称。"),
    "CH03-T005": Pointer("预期环境条件", "CH03-S001", "CH03-S001", "CCAR-25-R4",
                         "paragraph-b6606ab818e79344", "考虑服役中预期的环境条件，如温度和湿度的影响。",
                         "这是材料适用性条款中的服役环境举例，具体环境谱需按对象核定。"),
    "CH03-T006": Pointer("材料变异性", "CH03-S001", "CH03-S002", "AC-25-AA-2023-03",
                         "paragraph-0365741089afae2f", "材料变异性导致结构破坏的可能性降到最小。",
                         "请核对咨询通告中材料设计值的统计条件和适用范围。"),
    "CH03-T007": Pointer("批间变异", "CH03-S002", "CH03-S005", "AC-21-AA-2017-39",
                         "paragraph-3e04d014f5f84bf0", "应从不同批次材料中取样",
                         "这里说明如何复核供应商入厂报告，未给出批间变异的统计定义。"),
    "CH03-T009": Pointer("材料鉴定", "CH03-S005", "CH03-S005", "AC-21-AA-2017-39",
                         "paragraph-2e355e42edda7c1a", "此方法可用于连续长丝的鉴定或筛选",
                         "例子仅涉及连续长丝的筛选方法，不覆盖完整的复合材料鉴定。"),
    "CH03-T010": Pointer("入厂验收试验", "CH03-S005", "CH03-S005", "AC-21-AA-2017-39",
                         "paragraph-3e04d014f5f84bf0", "应具有原材料入厂复验计划",
                         "请核对复验计划与具体材料规范，不能仅据此确定全部验收试验。"),
    "CH03-T012": Pointer("试样", "CH03-S003", "CH03-S002", "AC-25-AA-2023-03",
                         "paragraph-dd0194d095118851", "额外的限制载荷试验范围 (如试样数量、载荷水平等)",
                         "这里只列举限制载荷试验的范围因素，不能据此定义试样或规定通用数量。"),
    "CH03-T013": Pointer("制造代表性", "CH03-S003", "CH03-S002", "AC-25-AA-2023-03",
                         "paragraph-f4e26c7559c48222", "试验件应采用批生产工艺制造出\n来的材料。",
                         "这里讨论材料性能合格审定试验件，具体构型及工艺代表性须另核。"),
    "CH03-T014": Pointer("精选材料", "CH03-S001", "CH03-S001", "CCAR-25-R4",
                         "paragraph-d3863bdd8b331e97", "如果在使用前对每一单项取样进行试验",
                         "这只是使用特定材料的条件之一，请连读下一段及完整条款。"),
    "CH04-T003": Pointer("工艺试验验证", "CH04-S002", "CH04-S002", "AC-25-AA-2023-03",
                         "paragraph-0326edbb764846ac", "工艺验证的对象是制造方法",
                         "这里讨论制造方法的正确性，试验内容和接受条件仍须核对具体规范。"),
    "CH04-T004": Pointer("工艺窗口", "CH04-S003", "CH04-S003", "AC-21-AA-2017-39",
                         "paragraph-2997cc12ffc60061", "在生产和最终检\n验过程中正确使用关键工艺参数",
                         "此处要求控制关键参数，未给出具体工艺窗口的上下限。"),
    "CH05-T001": Pointer("材料等同", "CH05-S001", "CH05-S001", "CCAR-25-R4",
                         "paragraph-5c16efdd59044558", "零件所用材料的适用性",
                         "材料适用性是核查起点，不能单凭本条判定变更前后材料等同。"),
    "CH05-T002": Pointer("工艺等同", "CH05-S001", "CH05-S001", "CCAR-25-R4",
                         "paragraph-9bf6fc2697f99477", "飞机的每种新制造方法必须通过试验大纲予以证实。",
                         "这里针对新制造方法的验证，未给出工艺等同的判定准则。"),
    "CH05-T006": Pointer("受影响区域", "CH05-S004", "CH05-S004", "AP-21-AA-2014-36",
                         "paragraph-36e0897e07b73c17", "在评估更改时，确定受影响的区域。",
                         "应结合设计更改范围和审定基础，核对受影响区域的边界。"),
    "CH05-T016": Pointer("构型基线", "CH05-S006", "CH05-S003", "CCAR-21-R5",
                         "paragraph-3bd3279536f32c79", "要求所需要的图纸、技术规范及其清单",
                         "这里只列示部分设计资料。构型基线还需核对适用版本及更改记录。"),
    "CH07-T007": Pointer("A基准", "CH07-S001", "CH07-S001", "CCAR-25-R4",
                         "paragraph-fc984caa2edf3c48", "则概率为99％，置\n信度95％。",
                         "原文给出单个元件失效情形的概率和置信度，未直接使用“A基准”这一名称。"),
    "CH07-T008": Pointer("B基准", "CH07-S001", "CH07-S001", "CCAR-25-R4",
                         "paragraph-fc984caa2edf3c48", "载元件的静不定结构，概率为90％，置信度95％。",
                         "原文给出载荷可安全重分配情形的概率和置信度，未直接使用“B基准”这一名称。"),
    "CH07-T009": Pointer("制造代表性", "CH07-S006", "CH07-S002", "AC-25-AA-2023-03",
                         "paragraph-f4e26c7559c48222", "试验件应采用批生产工艺制造出\n来的材料。",
                         "这里讨论材料性能合格审定试验件，具体构型及工艺代表性须另核。"),
    "CH08-T004": Pointer("离散源损伤", "CH08-S001", "CH08-S001", "CCAR-25-R4",
                         "paragraph-89a31966ca753648", "损伤容限(离散源)评定",
                         "请连读本款列举的致损原因和应满足的安全条件。"),
    "CH08-T007": Pointer("适航限制项目", "CH08-S001", "CH08-S006", "AC-25-AA-2022-01",
                         "paragraph-cad9d8a491be7ccb", "制定了结构适航限制项目",
                         "这里列举持续适航文件的内容。请按具体机型和批准文件核对限制项目。"),
    "CH09-T001": Pointer("试验大纲", "CH09-S003", "CH09-S001", "CCAR-25-R4",
                         "paragraph-9bf6fc2697f99477", "每种新制造方法必须通过试验大纲予以证实。",
                         "本款适用于新制造方法，不能推导出其他类型试验大纲的全部要求。"),
    "CH09-T003": Pointer("制造代表性", "CH09-S005", "CH09-S002", "AC-25-AA-2023-03",
                         "paragraph-ab6756c3d834151d", "(4) 试验件的代表性。",
                         "这是试验评估的一项考虑因素，制造工艺及构型是否有代表性须分别核对。"),
    "CH09-T004": Pointer("A基准", "CH09-S001", "CH09-S001", "CCAR-25-R4",
                         "paragraph-fc984caa2edf3c48", "则概率为99％，置\n信度95％。",
                         "原文给出单个元件失效情形的概率和置信度，未直接使用“A基准”这一名称。"),
    "CH09-T005": Pointer("B基准", "CH09-S001", "CH09-S001", "CCAR-25-R4",
                         "paragraph-fc984caa2edf3c48", "载元件的静不定结构，概率为90％，置信度95％。",
                         "原文给出载荷可安全重分配情形的概率和置信度，未直接使用“B基准”这一名称。"),
    "CH09-T009": Pointer("批间变异", "CH09-S002", "CH09-S005", "AC-21-AA-2017-39",
                         "paragraph-3e04d014f5f84bf0", "应从不同批次材料中取样",
                         "这里说明如何复核供应商入厂报告，未给出批间变异的统计定义。"),
    "CH09-T015": Pointer("试验—分析相关性", "CH09-S001", "CH09-S002", "AC-25-AA-2023-03",
                         "paragraph-ab6756c3d834151d", "试验结果与计算分析的对比。",
                         "原文将试验与分析的对比列为评估内容，未给出通用的相关性判据。"),
}


def _eligible(doc, sid, chapter, ledger):
    if (not doc or doc.get("source_id") != sid or doc.get("chapter_id") != chapter
            or doc.get("document_status") != "effective" or doc.get("evidence_restricted")
            or doc.get("content_kind") not in {"fulltext", "extracted"} or not doc.get("body", "").strip()
            or doc.get("review_status") not in {"pending", "approved"}):
        return False
    if ledger is None:  # An export has no private review ledger. The catalog is checked separately.
        return True
    decision = ledger.get(("source", sid), {}).get("review_status", doc["review_status"])
    return decision == doc["review_status"] and (decision == "pending" or approved_source(sid, ledger, {sid: doc}))


def related_passage(term, documents, ledger, *, stored=None):
    """Revalidate both ends of a pointer. A broken pointer leaves a visible gap."""
    tid, chapter = term["term_id"], term["chapter_id"]
    rule = POINTERS.get(tid)
    if (not rule or term.get("locator_status") != "source_only" or term.get("term") != rule.term
            or term.get("source_id") != rule.registration or tid[:4].lower() != chapter
            or term.get("review_status") not in {"pending", "approved"}
            or any(not _eligible(documents.get(sid), sid, chapter, ledger)
                   for sid in {rule.source, rule.registration})):
        return None
    doc = documents[rule.source]
    if doc.get("document_code") != rule.code or doc["body"].count(rule.quote) != 1:
        return None
    body_hash = hashlib.sha256(doc["body"].encode()).hexdigest()
    if stored is not None:
        # Existing rows have already been parsed. Recheck the live ledger and
        # binding without reparsing a book every time the sidebar is opened.
        if (not isinstance(stored, dict) or stored.get("body_sha256") != body_hash
                or stored.get("chapter_id") != chapter or stored.get("source_id") != rule.source
                or stored.get("anchor") != rule.anchor or stored.get("quote") != rule.quote
                or stored.get("note") != rule.note or stored.get("document_code") != rule.code):
            return None
        return stored
    runs = _reader_context(doc["body"], doc["content_kind"] == "extracted")
    if not any(p["kind"] == "paragraph" and p["id"] == rule.anchor and rule.quote in p["text"] for p in runs):
        return None
    return dict(source_id=rule.source, chapter_id=chapter, document_code=rule.code, anchor=rule.anchor,
                quote=rule.quote, label=_place_label(doc, rule.anchor, rule.quote), note=rule.note, body_sha256=body_hash)


def add_related_passages(terms, documents, ledger):
    results = []
    for term in terms:
        row = dict(term)
        row.pop("related_passage", None)
        passage = related_passage(row, documents, ledger)
        if passage:
            row["related_passage"] = passage
        results.append(row)
    return results


def current_glossary(db, rows):
    candidates = [row for row in rows if row.get("related_passage")]
    if candidates:
        documents = current_documents(db, candidates[0]["chapter_id"])
        ledger = current_ledger(db)
        for row in candidates:
            if not related_passage(row, documents, ledger, stored=row["related_passage"]):
                row.pop("related_passage")
    return rows
