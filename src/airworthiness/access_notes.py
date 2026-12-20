"""Attach source-bound access findings, separately from professional approval."""
import json
import warnings
from pathlib import Path
from urllib.parse import urlsplit

from .acquire_http import canonical_url


def _review_notes(payload):
    """Match by source, exact status URL and edition, never by title alone."""
    if payload["schema_version"] != 1:
        raise ValueError("unsupported standards review schema")
    for standard in payload["standards"]:
        url = canonical_url(standard["status_url"])
        entry = standard.get("access_url")
        if entry:
            parts = urlsplit(entry)
            if parts.scheme != "https" or parts.netloc not in {"openstd.samr.gov.cn", "hbba.sacinfo.org.cn"}:
                raise ValueError("unexpected standard access host")
        for source in standard["sources"]:
            key = source["source_id"], url, standard["standard_code"]
            note = standard["observation"]
            if source.get("locator"):
                pages = "、".join(map(str, source["pdf_pages"]))
                note += f"定位建议为{source['locator']}（PDF第{pages}页），涉及{source['topic']}。"
            note += source["next_step"]
            yield key, (note, payload["checked_at"], entry)


def _legacy_notes(payload):
    for standard in payload["standards"]:
        reason = standard.get("not_retrieved_reason")
        if isinstance(reason, str) and reason.strip():
            for source in standard.get("input_sources", []):
                key = source["source_id"], canonical_url(source["url_as_recorded"]), None
                yield key, (reason, standard.get("checked_at", ""), None)


def enrich_access_notes(root, records):
    folder = Path(root) / "data/verification"
    path = folder / "standards-review.json"
    current = path.is_file()
    if not current:
        path = folder / "standards-access.json"
    if not path.is_file():
        return
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        findings = dict(_review_notes(payload) if current else _legacy_notes(payload))
        for record in records:
            key = record.get("source_id"), record.get("url"), record.get("document_code") if current else None
            if key in findings and record.get("content_kind", "metadata") == "metadata":
                reason, checked, entry = findings[key]
                record.update(access_note=reason, access_checked_at=checked)
                if entry:
                    record["standard_access_url"] = entry
                if "reason" in record:
                    record.setdefault("previous_reason", record["reason"])
                    record["reason"] = reason
    except (ValueError, KeyError, TypeError, OSError) as exc:
        warnings.warn(f"Standard access evidence not applied: {exc}", RuntimeWarning, stacklevel=2)
