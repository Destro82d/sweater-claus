#!/usr/bin/env python3
"""Sweater Claus dashboard — intentionally the ugliest sweater on the internet.
Stdlib only. Run: python3 server.py  (PORT env, default 8080)"""
import html
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

from sweater_claus.engine import ISSUE, mode, run_agent

PAGE = """<!doctype html><html><head><meta charset=utf-8>
<title>🎄 SWEATER CLAUS 🎄</title><style>
body{margin:0;font-family:"Comic Sans MS",cursive;background:
repeating-linear-gradient(45deg,#0a5c1e 0 40px,#c40000 40px 80px,#0a5c1e 80px 120px);
color:#fff;text-align:center}
.wrap{max-width:860px;margin:24px auto;background:#7a0000;border:12px dashed gold;
border-radius:40px;padding:24px;box-shadow:0 0 60px #ff0}
h1{font-size:52px;color:#ffe600;text-shadow:4px 4px #0a5c1e,-2px -2px #c40000;
animation:blink 1s steps(2) infinite}
@keyframes blink{50%{color:#7CFC00}}
.marquee{font-size:22px;color:#0ff;letter-spacing:3px}
button{font:inherit;font-size:28px;background:gold;color:#7a0000;border:6px dotted #0a5c1e;
border-radius:30px;padding:14px 34px;cursor:pointer}
button:hover{background:#7CFC00;transform:rotate(-2deg) scale(1.05)}
.card{background:#fff8dc;color:#333;border:6px ridge #c40000;border-radius:24px;
padding:16px;margin:16px 0;text-align:left}
pre{background:#111;color:#7CFC00;padding:14px;border-radius:12px;overflow:auto;text-align:left}
.badge{display:inline-block;background:#0a5c1e;color:#ffe600;border-radius:20px;padding:4px 14px}
.snow{font-size:26px;letter-spacing:12px}
</style></head><body><div class=wrap>
<div class=snow>❄ ⛄ ❄ 🎁 ❄ 🦌 ❄</div>
<h1>🎄 SWEATER CLAUS 🎄</h1>
<p class=marquee>★ THE AGENT IN THE UGLIEST SWEATER ★ IT ACTS, IT DOESN'T JUST CHAT ★</p>
<p>Solo dev asleep? Sweater Claus picks up your <b>labelled bug issue</b>, reproduces it,
fixes it, proves it with tests, and opens the PR — through the GitHub connector,
so <b>your token never sits on the Sprite</b>.</p>
<p><span class=badge>MODE: %%MODE%%</span></p>
<div class=card><b>Issue #%%NUM%%: %%TITLE%%</b><br>%%BODY%%<br>
Labels: %%LABELS%%</div>
<form method=post action=/run><button>🧶 FIX IT, CLAUS! 🧶</button></form>
%%RESULT%%
<p class=snow>🧦 🍪 🧦 🥛 🧦</p>
</div></body></html>"""


def render(result_html=""):
    return (PAGE.replace("%%MODE%%", html.escape(mode()))
            .replace("%%NUM%%", str(ISSUE["number"]))
            .replace("%%TITLE%%", html.escape(ISSUE["title"]))
            .replace("%%BODY%%", html.escape(ISSUE["body"]))
            .replace("%%LABELS%%", html.escape(", ".join(ISSUE["labels"])))
            .replace("%%RESULT%%", result_html))


def result_html(r):
    rows = "".join(
        f"<li>{'✅' if s['ok'] else '⚠️'} <b>{html.escape(s['name'])}</b> — "
        f"{html.escape(s['detail'])}</li>" for s in r["steps"])
    packet = ""
    if r.get("pr_packet"):
        p = r["pr_packet"]
        live = r["mode"] == "live-connector" and p.get("connector_result")
        pr_link = (f"<br>PR: <a href='{html.escape(p['connector_result']['pr_url'])}'>"
                   f"{html.escape(p['connector_result']['pr_url'])}</a>") if live else ""
        packet = (f"<div class=card><b>{'PR opened via connector' if live else 'PR packet (demo — no real PR claimed)'}</b>{pr_link}"
                  f"<br>Branch: <code>{html.escape(p['branch'])}</code>"
                  f"<br>{html.escape(p['pr_title'])}"
                  f"<pre>{html.escape(p['diff'])}</pre>"
                  f"<i>{html.escape(p['proof_comment'])}</i></div>")
    return f"<div class=card><b>Run report ({html.escape(r['mode'])})</b><ul>{rows}</ul></div>{packet}"


class Handler(BaseHTTPRequestHandler):
    def _send(self, body, ctype="text/html; charset=utf-8", code=200):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/health":
            self._send(json.dumps({"ok": True, "app": "sweater-claus",
                                   "mode": mode()}), "application/json")
        elif self.path == "/":
            self._send(render())
        else:
            self._send("🎄 404 — lump of coal", code=404)

    def do_POST(self):
        if self.path == "/run":
            self._send(render(result_html(run_agent())))
        elif self.path == "/api/run":
            self._send(json.dumps(run_agent()), "application/json")
        else:
            self._send("🎄 404", code=404)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    print(f"Sweater Claus on :{port} mode={mode()}")
    HTTPServer(("0.0.0.0", port), Handler).serve_forever()
