"""FastAPI web app for Payday Planner Pro (Week 5).

Read-only customer dashboard. All internal calculations stay in USD; display
currency uses monthly-average ECB reference rates and is presentation-only.
"""

from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles

from payday.display import DISCLAIMER

from .routes import WEB_DIR, router, templates


def create_app() -> FastAPI:
    app = FastAPI(title="Payday Planner Pro", version="0.5.0")
    app.mount("/static", StaticFiles(directory=str(WEB_DIR / "static")), name="static")
    app.include_router(router)

    @app.exception_handler(404)
    async def not_found(request: Request, exc: HTTPException):  # noqa: ARG001
        detail = exc.detail if isinstance(exc.detail, str) else "Page not found."
        return templates.TemplateResponse(
            request,
            "error.html",
            {
                "status_code": 404,
                "title": "Workspace not found",
                "message": detail,
                "disclaimer": DISCLAIMER,
            },
            status_code=404,
        )

    @app.exception_handler(400)
    async def bad_request(request: Request, exc: HTTPException):  # noqa: ARG001
        detail = exc.detail if isinstance(exc.detail, str) else "Bad request."
        return templates.TemplateResponse(
            request,
            "error.html",
            {
                "status_code": 400,
                "title": "Invalid request",
                "message": detail,
                "disclaimer": DISCLAIMER,
            },
            status_code=400,
        )

    return app


app = create_app()
