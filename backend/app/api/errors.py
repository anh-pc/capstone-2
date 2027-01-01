from __future__ import annotations

import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.settings import scrub_object, scrub_secrets


class AppError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details


def get_trace_id(request: Request) -> str:
    tid = getattr(request.state, "trace_id", None)
    if isinstance(tid, str) and tid:
        return tid
    tid = request.headers.get("X-Trace-Id") or str(uuid.uuid4())
    request.state.trace_id = tid
    return tid


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        trace_id = get_trace_id(request)
        body: dict[str, Any] = {
            "code": exc.code,
            "message": scrub_secrets(exc.message),
            "trace_id": trace_id,
        }
        if exc.details is not None:
            body["details"] = scrub_object(exc.details)
        return JSONResponse(status_code=exc.status_code, content=body, headers={"X-Trace-Id": trace_id})

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        trace_id = get_trace_id(request)
        safe_errors = scrub_object(
            jsonable_encoder(exc.errors(), custom_encoder={Exception: str})
        )
        return JSONResponse(
            status_code=422,
            content={
                "code": "VALIDATION_ERROR",
                "message": "Dữ liệu đầu vào không hợp lệ",
                "trace_id": trace_id,
                "details": {"errors": safe_errors},
            },
            headers={"X-Trace-Id": trace_id},
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        trace_id = get_trace_id(request)
        code_map = {
            401: "UNAUTHORIZED",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            405: "METHOD_NOT_ALLOWED",
            409: "CONFLICT",
        }
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "code": code_map.get(exc.status_code, f"HTTP_{exc.status_code}"),
                "message": scrub_secrets(str(exc.detail)),
                "trace_id": trace_id,
            },
            headers={"X-Trace-Id": trace_id},
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        trace_id = get_trace_id(request)
        return JSONResponse(
            status_code=500,
            content={
                "code": "INTERNAL_ERROR",
                "message": f"Lỗi hệ thống nội bộ (trace_id={trace_id})",
                "trace_id": trace_id,
            },
            headers={"X-Trace-Id": trace_id},
        )
