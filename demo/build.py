"""Assemble the demo from the app's own interface. Usage: python demo/build.py OUTPUT_FOLDER"""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
out = Path(sys.argv[1])
shutil.copytree(ROOT / "app/static", out, dirs_exist_ok=True)
page = out / "index.html"
html = page.read_text(encoding="utf-8")


def swap(old, new):
    global html
    if old not in html:
        raise SystemExit(f"The page changed: {old!r} not found")
    html = html.replace(old, new)


for name in ("agent.js", "backend.js", "rules.json"):
    shutil.copy(ROOT / "demo" / name, out)
swap('"/static/app.css"', '"app.css"')
swap('"/static/logo.svg"', '"logo.svg"')
swap('</head>', '<style>.sidebar>.new-btn{min-width:0}@media(min-width:900px){.samples{grid-template-columns:1fr 1fr!important}}</style></head>')
swap('<script src="/static/app.js"></script>', '<script src="agent.js"></script>\n<script src="backend.js"></script>\n<script src="app.js"></script>')

page.write_text(html, encoding="utf-8")
