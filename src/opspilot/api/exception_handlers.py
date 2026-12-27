from fastapi import Request, status
from fastapi.responses import JSONResponse


async def handle_unexpected_error(
    request: Request,
    _exc: Exception,
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None)

    headers = {}

    if isinstance(request_id, str):
        headers["X-Request-ID"] = request_id

    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Internal Server Error"},
        headers=headers,
    )
