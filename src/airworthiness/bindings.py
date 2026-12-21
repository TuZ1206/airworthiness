"""Keep acquisition evidence separate from mutable chapter annotations."""
import hashlib
import json
import re
from pathlib import Path

from .identity import normalize_code


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def original_files(entry):
    return [entry.get("original_sha256"), entry.get("archive_member_sha256", ""),
            *[part["original_sha256"] for part in entry.get("originals", [])]]


def acquisition_key(entry):
    fields = ("source_sha256", "landing_url", "content_kind", "url", "request_url", "sha256",
              "original_sha256", "originals", "archive_member", "archive_member_sha256", "page_count")
    return digest(json.dumps({k: entry.get(k) for k in fields}, sort_keys=True, ensure_ascii=False))


def source_identity(row):
    return {field: row.get(field) for field in
            ("source_id", "document_code", "publish_date", "title", "document_status", "url")}


def chapter_evidence(text):
    # Ignore prose and cross-references in the editorial excerpt. Any change
    # to the official links or checksums in the header requires another check.
    header = re.split(r"(?m)^## |^核验摘录", text, maxsplit=1)[0]
    return sorted(set(re.findall(r"https?://[^\s)<>]+|(?i:\b[a-f0-9]{64}\b)", header)))


def load_bindings(root):
    path = Path(root) / "data/verification/source-bindings.json"
    return json.loads(path.read_text(encoding="utf-8"))["records"] if path.exists() else {}


def source_binding_matches(row, entry, binding=None, original=""):
    if binding is None:
        return entry.get("source_sha256") == row["sha256"] and entry.get("landing_url") == row["url"]
    if (binding["registration"] != source_identity(row)
            or binding["acquisition_key"] != acquisition_key(entry)
            or binding["chapter_evidence"] != chapter_evidence(original)):
        return False
    if row["sha256"] == binding["checked_chapter_sha256"]:
        return True
    # Notes may change independently only if the chapter still explicitly
    # points to all verified original files, including any archive member.
    hashes = {h for h in original_files(entry) if h}
    return bool(hashes) and hashes.issubset(binding["chapter_evidence"])


def can_share(target, donor, pin=None):
    code = normalize_code(target.get("document_code"))
    if (not code or any(s in code for s in ("未标", "未列", "不适用", "官网"))
            or code != normalize_code(donor.get("document_code"))
            or not target.get("publish_date") or not target.get("document_status")
            or any(target.get(k) != donor.get(k) for k in ("url", "publish_date", "document_status"))
            or target.get("acquisition", {}).get("skip_reason")
            or donor.get("review_status") in {"rejected", "update_required"}):
        return False
    def fingerprints(item):
        origin = item.get("body_provenance") or item.get("uploaded_provenance") or {}
        return tuple(h for h in [*original_files(origin), origin.get("pdf_sha256")] if h)
    a, b = fingerprints(target), fingerprints(donor)
    if pin:
        return (donor["source_id"] == pin["donor"] and donor["sha256"] == pin["donor_sha256"]
                and target["sha256"] == pin["target_sha256"] and b == (pin["pdf_sha256"],)
                and all(item["uploaded_provenance"]["pdf_url"] == pin["pdf_url"]
                        and item["acquisition"].get("original_sha256") == pin["landing_sha256"]
                        for item in (target, donor)))
    if a and b:
        return a == b
    return bool(target.get("sha256")) and target["sha256"] == donor.get("sha256")
