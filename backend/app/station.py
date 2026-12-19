"""Serve the verified station UI alongside the unchanged authenticated pilot API."""
from starlette.responses import FileResponse

from .release import verify

release, assets = verify()

from .pilot import app as pilot

pilot.state.release = release
pages = {"/", "/3d", "/process", "/data-ingestion", "/footprint", "/account",
         "/optimization", "/prediction", "/technology", "/factors", "/assistant", "/game"}


async def app(scope, receive, send):
    if scope["type"] == "http" and scope["method"] in {"GET", "HEAD"}:
        path = scope["path"]
        key = "/index.html" if path in pages else path
        if key in assets:
            response = FileResponse(assets[key], headers={
                "Cache-Control": "no-cache",
                "X-Station-Release": release,
            })
            return await response(scope, receive, send)
    return await pilot(scope, receive, send)
