"""Serve one consistent HTML, CSS and JavaScript build per application process."""

import hashlib
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, Response

STATIC = Path(__file__).parent / "static"
TYPES = {".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml"}


def install_frontend(service: FastAPI):
    # Snapshot the assets with the HTML. A redeploy must never serve new bytes at
    # an old, cacheable URL, including when a file is replaced on disk in place.
    assets = {}
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    digest = hashlib.sha256(html.encode())
    for path in sorted(STATIC.iterdir()):
        if path.suffix not in TYPES or not path.is_file():
            continue
        data = path.read_bytes()
        assets[path.name] = data, TYPES[path.suffix]
        digest.update(path.name.encode() + b"\0" + hashlib.sha256(data).digest())
    prefix = "/assets/" + digest.hexdigest()[:20] + "/"
    html = html.replace('"/static/', '"' + prefix)

    @service.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def dashboard():
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})

    @service.api_route(prefix + "{filename}", methods=["GET", "HEAD"], include_in_schema=False)
    async def asset(filename: str):
        if filename not in assets:
            raise HTTPException(404)
        content, media_type = assets[filename]
        return Response(
            content,
            media_type=media_type,
            headers={"Cache-Control": "private, max-age=31536000, immutable"},
        )

    @service.get("/static/{filename}", include_in_schema=False)
    async def legacy_asset(filename: str):
        if filename not in assets:
            raise HTTPException(404)
        return RedirectResponse(prefix + filename, headers={"Cache-Control": "no-store"})
