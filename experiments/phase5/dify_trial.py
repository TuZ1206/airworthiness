"""Dify Knowledge API experiment. Only a new private synthetic dataset can be modified."""
import argparse
import getpass
from http.client import HTTPConnection
import json
from pathlib import Path
import re
import secrets
import time
import sys
from uuid import UUID

from .fixtures import DATA, authorized

FIELDS = ("source_id", "title", "version", "url", "locator", "sha256")
PORT = 18783


def request(method, path, token, body=None):
    # Direct TCP to loopback. Never use HTTP_PROXY, cloud endpoints or redirects.
    connection = HTTPConnection("127.0.0.1", PORT, timeout=20)
    try:
        headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        connection.request(method, "/v1" + path, raw, headers)
        response = connection.getresponse()
        if response.status not in (200, 201, 204):
            raise RuntimeError(f"Dify returned HTTP {response.status} for {method}")
        data = response.read(2_000_001)
        if len(data) > 2_000_000:
            raise ValueError("oversized service response")
        return json.loads(data) if data else {}
    finally:
        connection.close()


def await_index(call, base, batch, document):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,120}", batch):
        raise ValueError("unexpected batch ID")
    for _ in range(60):
        status = call("GET", f"{base}/documents/{batch}/indexing-status")
        record = next((r for r in status["data"] if r["id"] == document), None)
        if not record or record.get("error") or record["indexing_status"] in ("error", "paused", "stopped"):
            raise RuntimeError("indexing did not succeed")
        if record["indexing_status"] == "completed":
            return
        time.sleep(1)
    raise TimeoutError("indexing did not finish within the trial window")


def run_trial(call, mode):
    sources, _, _ = authorized()
    name = "SITP-LAB-" + secrets.token_hex(6)
    created = call("POST", "/datasets", dict(name=name, permission="only_me", provider="vendor",
                                              indexing_technique="economy"))
    if created.get("name") != name or created.get("permission") != "only_me":
        raise RuntimeError("server did not confirm a newly created private lab dataset")
    base = "/datasets/" + str(UUID(created["id"]))
    report = dict(mode=mode, synthetic_only=True, indexing="economy / keyword_search",
                  metadata_verified=[], before=[], after=[], deleted=False)
    try:
        fields = {}
        for field in FIELDS:
            result = call("POST", base + "/metadata", dict(type="string", name=field))
            fields[field] = str(UUID(result["id"]))
        ids = {}
        for sid, source in sources.items():
            response = call("POST", base + "/document/create-by-text",
                            dict(name=sid, text=source["text"], doc_language="Chinese",
                                 indexing_technique="economy", process_rule={"mode": "automatic"}))
            document = str(UUID(response["document"]["id"]))
            if document in ids.values():
                raise RuntimeError("reused document ID")
            ids[sid] = document
            await_index(call, base, response["batch"], document)
            values = [dict(name=k, id=v, value=source[k]) for k, v in fields.items()]
            call("POST", base + "/documents/metadata",
                 {"operation_data": [dict(document_id=document, metadata_list=values)]})
            detail = call("GET", base + "/documents/" + document)
            actual = {field["name"]: field["value"] for field in detail["doc_metadata"]}
            if detail["id"] != document or any(actual.get(k) != source[k] for k in FIELDS):
                raise RuntimeError("metadata round-trip mismatch")
            report["metadata_verified"].append(sid)
        reverse = {value: key for key, value in ids.items()}

        for phase in ("before", "after"):
            if phase == "after":
                # A revoked citation is no longer allowed even if the remote index lags.
                call("DELETE", base + "/documents/" + ids["LAB-A"])
            for kind, query in DATA["retrieval"]:
                started = time.perf_counter()
                result = call("POST", base + "/retrieve",
                              dict(query=query, retrieval_model={"search_method": "keyword_search",
                                   "top_k": 3, "reranking_enable": False, "score_threshold_enabled": False}))
                raw, allowed = [], []
                for record in result["records"]:
                    segment = record["segment"]
                    parent = segment.get("document") or {}
                    sid = reverse.get(segment.get("document_id"))
                    if not sid or parent.get("id") != ids[sid]:
                        raise RuntimeError("untraceable retrieval record")
                    raw.append(sid)
                    meta = parent.get("doc_metadata") or {}
                    chunk = segment.get("content", "").strip()
                    verified = (chunk and chunk in sources[sid]["text"]
                                and all(meta.get(k) == sources[sid][k] for k in FIELDS))
                    if verified and not (phase == "after" and sid == "LAB-A"):
                        allowed.append(sid)
                report[phase].append(dict(kind=kind, query=query, raw=raw, verified=allowed,
                                           elapsed_ms=round((time.perf_counter() - started) * 1000, 3)))
        report["target_hits"] = sum("LAB-A" in row["verified"][:3] for row in report["before"])
        report["stale_raw_hits"] = sum("LAB-A" in row["raw"] for row in report["after"])
        report["stale_verified_hits"] = sum("LAB-A" in row["verified"] for row in report["after"])
    finally:
        call("DELETE", base)
        report["deleted"] = True
    return report


class SyntheticContract:
    """Local API double for control-flow verification. It performs no search or ranking."""
    def __init__(self, stale=False, bad_metadata=False):
        self.docs, self.deleted = {}, False
        self.stale, self.bad_metadata = stale, bad_metadata
        self.base = "/datasets/" + str(UUID(int=1))

    def __call__(self, method, path, data=None):
        if (method, path) == ("POST", "/datasets"):
            return {**data, "id": self.base.split("/")[-1]}
        if not (path == self.base or path.startswith(self.base + "/")):
            raise ValueError("unexpected dataset")
        route = path[len(self.base):]
        if method == "POST" and route == "/metadata":
            return dict(id=str(UUID(int=20 + FIELDS.index(data["name"]))))
        if method == "POST" and route == "/document/create-by-text":
            key = str(UUID(int=len(self.docs) + 2))
            self.docs[key] = dict(id=key, text=data["text"], name=data["name"], enabled=True)
            return dict(document=self.docs[key], batch=key)
        if method == "GET" and route.endswith("/indexing-status"):
            return dict(data=[dict(id=route.split("/")[2], indexing_status="completed")])
        if method == "POST" and route == "/documents/metadata":
            value = data["operation_data"][0]
            self.docs[value["document_id"]]["doc_metadata"] = value["metadata_list"]
            return {"result": "success"}
        if method == "GET" and route.startswith("/documents/"):
            return self.docs[route.split("/")[-1]]
        if method == "DELETE" and route.startswith("/documents/"):
            self.docs[route.split("/")[-1]]["enabled"] = False
            return {}
        if method == "POST" and route == "/retrieve":
            doc = next(d for d in self.docs.values() if d["name"] == "LAB-A")
            if not self.stale and not doc["enabled"]:
                return {"records": []}
            metadata = {row["name"]: row["value"] for row in doc["doc_metadata"]}
            if self.bad_metadata:
                metadata["version"] = "superseded"
            return {"records": [{"segment": dict(content=doc["text"], document_id=doc["id"],
                                                 document=dict(id=doc["id"], doc_metadata=metadata))}]}
        if method == "DELETE" and not route:
            self.deleted = True
            self.docs.clear()
            return {}
        raise ValueError("unsupported trial request")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--live-project", type=Path, help="fresh project from compose_lab.py; no cloud URL accepted")
    args = parser.parse_args()
    if args.live_project:
        from .compose_lab import check_live

        check_live(args.live_project)
        if not sys.stdin.isatty():
            parser.error("请使用交互终端输入隔离实例的密钥")
        token = getpass.getpass("隔离实例中新建的知识库 API 密钥（不会写入文件） ")
        if not token or not token.isascii() or not token.isprintable():
            parser.error("需要本次试验专用的本地密钥")
        result = run_trial(lambda method, path, data=None: request(method, path, token, data), "live")
        filename = "dify-live.json"
    else:
        result = dict(mode="mock_only", reason="固定返回 LAB-A，仅验证请求、溯源和撤销过滤，不测召回率。",
                      normal=run_trial(SyntheticContract(), "mock"),
                      stale_index=run_trial(SyntheticContract(stale=True), "mock"),
                      wrong_version=run_trial(SyntheticContract(bad_metadata=True), "mock"))
        filename = "dify-contract.json"
    args.output.mkdir(parents=True, exist_ok=True)
    path = args.output / filename
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(path)


if __name__ == "__main__":
    main()
