"""Warm the local reader, refresh the blank review packet and launch the demonstration."""
import argparse
import hashlib
from http.client import HTTPConnection
import json
from pathlib import Path
import subprocess
import sys
import threading
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from waitress import create_server
from airworthiness.app import create_app
from airworthiness.review_workbench import build_packet, data_signature
from airworthiness.question_model import QuestionModel
from build_review_workbench import write_packet

HOST = "127.0.0.1"
PORT = 5000
URL = f"http://{HOST}:{PORT}/mentor-demo"


def ready():
    connection = HTTPConnection(HOST, PORT, timeout=3)
    try:
        connection.request("GET", "/api/navigation")
        result = connection.getresponse()
        if result.status == 200 and json.loads(result.read(4096)).get("navigation_only") is True:
            return True
        raise SystemExit("5000 端口已被其他服务占用，请先检查占用程序。")
    except ConnectionRefusedError:
        return False
    except (OSError, ValueError, AttributeError) as exc:
        raise SystemExit("本机 5000 端口响应异常，请确认现有服务。") from exc
    finally:
        connection.close()


def packet_current(folder):
    try:
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf8"))
        if manifest["data_signature"] != data_signature(ROOT):
            return False
        for name in ("index.html", "references.csv", "chapter01.csv"):
            if hashlib.sha256((folder / name).read_bytes()).hexdigest() != manifest["files"][name]:
                return False
        return manifest["files"]["index.html"] == manifest["html_sha256"]
    except (KeyError, ValueError, OSError, TypeError):
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--evaluate", action="store_true", help="重跑固定题及独立补充题，保持离线。")
    parser.add_argument("--prepare-only", action="store_true")
    args = parser.parse_args()
    if not args.prepare_only and ready():
        print("演示已经运行。切换模式、重建或重新评测前请先停止旧服务。", URL)
        if not args.no_browser:
            webbrowser.open(URL)
        return
    print("校验资料和本机索引。首次建立索引可能需要几分钟。", flush=True)
    app = create_app({"QUESTION_MODEL": QuestionModel()})
    candidates = app.extensions["question_navigator"].index.load()[1]
    folder = ROOT / ".cache/review-phase5"
    if not packet_current(folder):
        write_packet(folder, build_packet(ROOT))
    if args.evaluate:
        for options in ([], ["--holdout"]):
            subprocess.run([sys.executable, str(ROOT / "scripts/evaluate_navigation.py"), *options],
                           cwd=ROOT, check=True)
    print(f"已载入 {len(candidates)} 个可导航的来源登记，工作台已校验。", flush=True)
    if args.prepare_only:
        return
    server = create_server(app, host=HOST, port=PORT, threads=4)
    print("本机演示已就绪", URL, "　按 Ctrl+C 停止服务。", flush=True)
    if not args.no_browser:
        threading.Timer(.5, webbrowser.open, args=(URL,)).start()
    server.run()


if __name__ == "__main__":
    main()
