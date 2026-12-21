"""Render the same property directory and status labels as the public export."""
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / ".cache/property-preview"
sys.path.insert(0, str(ROOT / "src"))

from airworthiness.app import create_app
from airworthiness.static_export import _property_page


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        app = create_app({"DATA_ROOT": ROOT, "DATABASE": Path(temp) / "preview.sqlite3"})
        html = _property_page(app.test_client(), "/airworthiness")
    html = html.replace(b"/airworthiness/static/properties-preview.css", b"properties-preview.css")
    (OUT / "index.html").write_bytes(html)
    shutil.copyfile(ROOT / "src/airworthiness/web/static/properties-preview.css", OUT / "properties-preview.css")
    print(f"Property preview: {OUT / 'index.html'}")


if __name__ == "__main__":
    main()
