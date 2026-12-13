"""Error responses shared by every router."""

from fastapi import Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


async def invalid_request(_: Request, error: RequestValidationError) -> JSONResponse:
    """Report validation errors without quoting the rejected input.

    FastAPI's own report includes the input, and fails with a 500 when that cannot be
    written as JSON: NaN, or text that has no UTF-8 form.
    """
    detail = [{key: item[key] for key in ("type", "loc", "msg")} for item in error.errors()]
    return JSONResponse({"detail": detail}, status.HTTP_422_UNPROCESSABLE_CONTENT)
