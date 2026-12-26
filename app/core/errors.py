"""Errors the API returns as {"error": {"code", "message", "details"}}, with a message a person can act on."""
from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class AppError(Exception):
    code = "ERROR"
    status_code = 400

    def __init__(self, message: str, *, details: Any = None) -> None:
        super().__init__(message)
        self.message, self.details = message, details


class ValidationFailed(AppError):
    code, status_code = "VALIDATION_ERROR", 422


class NotSignedIn(AppError):
    code, status_code = "NOT_SIGNED_IN", 401


class NotAllowed(AppError):
    code, status_code = "NOT_ALLOWED", 403


class NotFound(AppError):
    code, status_code = "NOT_FOUND", 404


class Conflict(AppError):
    code, status_code = "CONFLICT", 409


class TooMany(AppError):
    code, status_code = "TOO_MANY", 429


def _body(code: str, message: str, details: Any = None) -> dict:
    return {"error": {"code": code, "message": message, "details": details}}


def _wants_page(request: Request) -> bool:
    """A person opening an address in the browser gets a page; the portal's own scripts and the console get JSON."""
    p = request.url.path
    return request.method == "GET" and not p.startswith(("/api/", "/internal/", "/static/", "/health/")) and "text/html" in request.headers.get("accept", "")


def _page(request: Request, status: int, title: str, text: str):
    from app.web.pages import error_page

    return error_page(request, status, title, text)


def install(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app(request: Request, exc: AppError):
        return JSONResponse(_body(exc.code, exc.message, exc.details), status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def _invalid(request: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        where = ".".join(str(x) for x in first.get("loc", ())[1:]) or "the form"
        return JSONResponse(_body("VALIDATION_ERROR", f"Check {where}: {first.get('msg', 'it is not valid')}.",
                                  [{"field": ".".join(str(x) for x in e.get("loc", ())[1:]), "message": e.get("msg")} for e in exc.errors()]),
                            status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        msg = {404: "Not found.", 405: "Not allowed here."}.get(exc.status_code, str(exc.detail))
        if _wants_page(request) and exc.status_code in (404, 405):
            return _page(request, 404, "This page is not here", "The address may be mistyped, or the page has moved.")
        return JSONResponse(_body("HTTP_" + str(exc.status_code), msg), status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def _crash(request: Request, exc: Exception):
        import logging

        logging.getLogger("app").exception("unhandled error on %s %s", request.method, request.url.path)
        if _wants_page(request):
            return _page(request, 500, "Something went wrong", "The school system could not open this page. Try again in a minute; if it keeps happening, tell the school office.")
        return JSONResponse(_body("INTERNAL_ERROR", "Something went wrong. Please try again."), status_code=500)
