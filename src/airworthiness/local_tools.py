"""Loopback-only question routing, private review packet and mentor walkthrough."""
import base64
from functools import wraps
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from flask import abort, jsonify, make_response, render_template, request

from . import catalog
from .navigation import Navigator
from .question_model import MODEL


def _local(view):
    @wraps(view)
    def check(*args, **kwargs):
        if request.remote_addr not in {"127.0.0.1", "::1"} or urlsplit(request.host_url).hostname not in {
            "localhost", "127.0.0.1", "::1"
        }:
            abort(403)
        if request.method == "POST":
            origin = request.headers.get("Origin")
            if ((origin and origin != request.host_url.rstrip("/")) or
                    request.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none")):
                abort(403)
        return view(*args, **kwargs)
    return check


def _review(root):
    from .review_workbench import data_signature

    packet = root / ".cache/review-phase5"
    try:
        manifest = json.loads((packet / "manifest.json").read_text("utf-8"))
        raw = (packet / "index.html").read_bytes()
        if (manifest["html_sha256"] != hashlib.sha256(raw).hexdigest()
                or manifest["data_signature"] != data_signature(root)):
            raise ValueError("Stale review packet")
        # Hash inline blocks in the same way as an HTML parser, including CRLF normalization.
        html = raw.decode().replace("\r\n", "\n").replace("\r", "\n")
        policy = ["default-src 'none'", "base-uri 'none'", "frame-ancestors 'none'", "form-action 'none'"]
        for tag in ("script", "style"):
            blocks = re.findall(r"<" + tag + r">([\s\S]*?)</" + tag + ">", html)
            if len(blocks) != 1:
                raise ValueError("Unexpected workbench layout")
            value = base64.b64encode(hashlib.sha256(blocks[0].encode()).digest()).decode()
            policy.append(f"{tag}-src 'sha256-{value}'")
    except (OSError, ValueError, KeyError, TypeError):
        return make_response(render_template("phase5_pending.html"), 409)
    response = make_response(html)
    response.headers["Content-Security-Policy"] = "; ".join(policy)
    return response


def register_local_tools(app):
    root = Path(app.config["DATA_ROOT"])
    database = Path(app.config["DATABASE"])
    nav = Navigator(root, database, app.config.get("QUESTION_MODEL"))
    app.extensions["question_navigator"] = nav

    @app.route("/api/navigation", methods=["POST", "GET"])
    @_local
    def question_navigation():
        if request.method in {"GET", "HEAD"}:
            return jsonify(model_available=nav.model.available, model=MODEL, mock=nav.model.mock,
                           max_length=200, navigation_only=True)
        if request.content_length is not None and request.content_length > 4096:
            abort(413)
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or set(body) - {"question", "allow_external"}:
            abort(400, description="请只提交问题和本次外发选择。")
        question = body.get("question")
        consent = body.get("allow_external", False)
        if (type(consent) is not bool or not isinstance(question, str) or not question.strip()
                or len(question) > 200 or any(ord(c) < 32 or 127 <= ord(c) < 160 or
                                             0xD800 <= ord(c) <= 0xDFFF for c in question)):
            abort(400, description="请输入 1 至 200 字的单行问题，外发选择必须为布尔值。")
        with catalog.connect(database) as db:
            value = db.execute("SELECT value FROM metadata WHERE key='fingerprint'").fetchone()
        if not value or json.loads(value[0]) != catalog.input_fingerprint(root):
            abort(409, description="资料或审核记录已变化。请重新运行本机启动脚本，再查询新版本。")
        return jsonify(nav.navigate(question.strip(), allow_external=consent))

    @app.get("/review-workbench")
    @_local
    def review_workbench():
        return _review(root)

    @app.get("/mentor-demo")
    @_local
    def mentor_demo():
        quality = catalog.quality(database)
        signature = catalog.input_fingerprint(root)

        def measurement(name, directory="phase5"):
            try:
                data = json.loads((root / ".cache" / directory / name).read_text("utf-8"))
                return data if data.get("catalog_signature") == signature else None
            except (ValueError, OSError, AttributeError):
                return None
        blind = measurement("blind.json", "phase6/improved")
        safety = measurement("blind.json", "phase6/privacy")
        if not (blind and safety and blind.get("question_sha256") and
                blind["question_sha256"] == safety.get("question_sha256")):
            safety = None
        return render_template("mentor_demo.html", quality=quality, report=measurement("evaluation.json"),
                               holdout=measurement("holdout.json"),
                               first=measurement("acceptance.json", "phase6/verified"),
                               retest=measurement("acceptance.json", "phase6/postguard"),
                               blind=blind, safety=safety,
                               optimized=measurement("acceptance.json", "phase6/improved"),
                               available=nav.model.available, mock=nav.model.mock)
