"""Build a local approximation of GitHub's README image layout for visual QA."""
import html
import json
from pathlib import Path

from generate import ROOT, picture, profile_body

config = json.loads((ROOT / "profile.json").read_text(encoding="utf-8"))
body = picture("terminal", "Alejandro Reyes: ASCII profile", True) + profile_body(config)

document = '''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Arphael - Local preview</title><style>
:root {color-scheme:light dark;--bg:#fff;--fg:#17351e;--line:#c5d6b9;--link:#326112}
@media(prefers-color-scheme:dark){:root{--bg:#0d1117;--fg:#e5f2dc;--line:#344531;--link:#bef264}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.65 system-ui,sans-serif}main{max-width:1024px;margin:32px auto;padding:24px 32px;border:1px solid var(--line);border-radius:8px}img{max-width:100%;height:auto;vertical-align:middle}a{color:var(--link)}h2{font-size:24px;line-height:1.3;margin:32px 0 16px;padding-bottom:8px;border-bottom:1px solid var(--line)}ul{padding-left:24px}li{margin:6px 0}footer{margin-top:32px;font-size:12px}@media(max-width:600px){main{margin:0;padding:16px;border:0}h2{font-size:22px}}
</style><main>''' + body + '<footer>Local preview. The published profile uses the GitHub README interface.</footer></main></html>'
(ROOT / "preview.html").write_text(document, encoding="utf-8")
print("Preview generated: preview.html")
