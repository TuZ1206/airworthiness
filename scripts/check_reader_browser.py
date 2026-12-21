"""Run the optional reader smoke test in an isolated, headless browser.

Requires Node.js with playwright and a Chromium browser. With the package
installed in editable mode, run python scripts/check_reader_browser.py
--channel msedge, or pass --site <export-directory> for a Pages snapshot.
Use --review-links to check canonical and legacy professional review links.
"""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile
import threading

from werkzeug.exceptions import NotFound
from werkzeug.middleware.shared_data import SharedDataMiddleware
from werkzeug.serving import make_server

from airworthiness.app import create_app

ROOT = Path(__file__).resolve().parents[1]


def static_site(folder):
    """Serve only this export and emulate Pages directory routing."""
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    base = manifest["base_path"]
    if not re.fullmatch(r"(?:/[A-Za-z0-9_-]+)*", base):
        raise ValueError("Invalid base path")
    serve = SharedDataMiddleware(NotFound(), {base + "/": str(folder.resolve())})

    def app(environ, start_response):
        if environ["PATH_INFO"].endswith("/"):
            environ["PATH_INFO"] += "index.html"
        return serve(environ, start_response)

    return app, base


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=Path)
    parser.add_argument("--review-links", action="store_true", help="Click all first-chapter citations")
    parser.add_argument("--channel", default="")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    script = "review_links_browser.cjs" if args.review_links else "reader_browser.cjs"
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        if args.site:
            app, prefix = static_site(args.site)
        else:
            app = create_app({"DATA_ROOT": ROOT, "DATABASE": Path(temp) / "reader-smoke.sqlite3"})
            prefix = ""
        with make_server("127.0.0.1", 0, app, threaded=True) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                subprocess.run([
                    "node", str(ROOT / "tests" / script),
                    f"http://127.0.0.1:{server.server_port}{prefix}",
                    "static" if args.site else "web", args.channel, str(args.screenshots or ""),
                ], check=True, timeout=600 if args.review_links else 300)
            finally:
                server.shutdown()


if __name__ == "__main__":
    main()
