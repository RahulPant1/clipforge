"""The built UI (frontend/dist, `npm run build`) served by the API itself: one origin on :8000, no Vite. This is what
the desktop launcher opens (scripts/start.sh, scripts/desktop/). In development, Vite on :5173 still proxies /api.

Only "/" and "/assets/*" are taken (the app has no client-side routes), so no API path can be shadowed. index.html
is sent with no-cache so a rebuild shows at the next reload; the assets carry content hashes in their names.
"""
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

NOT_BUILT = """<!doctype html><meta charset="utf-8"><title>ClipForge</title>
<body style="font-family:system-ui;max-width:36rem;margin:4rem auto;line-height:1.5">
<h1>ClipForge's screens are not built yet</h1>
<p>The API is running, but <code>{dist}</code> is missing. Build them once:</p>
<pre>cd frontend &amp;&amp; npm install &amp;&amp; npm run build</pre>
<p>then reload this page. <code>bash scripts/start.sh</code> does this for you; in development use
<code>bash scripts/dev.sh</code> and open <a href="http://localhost:5173">localhost:5173</a>.</p>
<p><a href="/docs">API docs</a></p></body>"""


def mount(app: FastAPI, dist: Path) -> None:
    @app.get("/", include_in_schema=False)
    def index():
        page = dist / "index.html"
        if page.is_file():
            return FileResponse(page, headers={"Cache-Control": "no-cache"})
        return HTMLResponse(NOT_BUILT.format(dist=dist), status_code=503)

    # check_dir=False: the folder may appear after startup (first build) without a restart
    app.mount("/assets", StaticFiles(directory=dist / "assets", check_dir=False), name="ui-assets")
