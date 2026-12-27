from collections.abc import Awaitable, Callable
from time import perf_counter

import structlog
from fastapi import Request, Response

logger = structlog.get_logger(__name__)


def _get_route_path(request: Request) -> str:
    route = request.scope.get("route")
    path = getattr(route, "path", None)

    return path if isinstance(path, str) else "unmatched"


async def log_requests(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    start_time = perf_counter()

    try:
        response = await call_next(request)
    except Exception as exc:
        duration_ms = (perf_counter() - start_time) * 1000

        logger.error(
            "http_request_failed",
            method=request.method,
            path=_get_route_path(request),
            status_code=500,
            duration_ms=round(duration_ms, 2),
            error_type=type(exc).__name__,
        )

        raise

    duration_ms = (perf_counter() - start_time) * 1000

    log = logger.error if response.status_code >= 500 else logger.info

    log(
        "http_request_completed",
        method=request.method,
        path=_get_route_path(request),
        status_code=response.status_code,
        duration_ms=round(duration_ms, 2),
    )

    return response
