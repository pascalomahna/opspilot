import asyncio
from unittest.mock import patch
from uuid import UUID

import pytest
import structlog
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import ASGITransport, AsyncClient
from structlog.testing import capture_logs

from opspilot.api.exception_handlers import handle_unexpected_error
from opspilot.api.middleware.request_id import RequestIdMiddleware
from opspilot.api.middleware.request_logging import log_requests
from opspilot.main import app


@pytest.fixture
def request_id_app() -> FastAPI:
    test_app = FastAPI()

    test_app.middleware("http")(log_requests)
    test_app.add_middleware(RequestIdMiddleware)
    test_app.add_exception_handler(
        Exception,
        handle_unexpected_error,
    )

    @test_app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @test_app.get("/failure")
    async def failure() -> None:
        raise RuntimeError("Simulated backend exception")

    return test_app


def test_response_contains_request_id() -> None:
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert UUID(response.headers["X-Request-ID"]).version == 4


def test_requests_receive_different_ids() -> None:
    with TestClient(app) as client:
        first_response = client.get("/health")
        second_response = client.get("/health")

    assert first_response.status_code == 200
    assert second_response.status_code == 200

    assert (
        first_response.headers["X-Request-ID"]
        != second_response.headers["X-Request-ID"]
    )


def test_client_supplied_request_id_is_ignored() -> None:
    with TestClient(app) as client:
        response = client.get(
            "/health",
            headers={"X-Request-ID": "client-supplied"},
        )

    assert response.status_code == 200

    request_id = response.headers["X-Request-ID"]

    assert request_id != "client-supplied"
    assert UUID(request_id).version == 4


def test_not_found_response_contains_request_id() -> None:
    with TestClient(app) as client:
        response = client.get("/nonexistent")

    assert response.status_code == 404
    assert UUID(response.headers["X-Request-ID"]).version == 4


def test_unexpected_error_contains_request_id(
    request_id_app: FastAPI,
) -> None:
    with TestClient(
        request_id_app,
        raise_server_exceptions=False,
    ) as client:
        response = client.get("/failure")

    assert response.status_code == 500
    assert UUID(response.headers["X-Request-ID"]).version == 4
    assert response.json() == {"detail": "Internal Server Error"}


def test_unexpected_error_handler_is_registered() -> None:
    assert app.exception_handlers[Exception] is handle_unexpected_error


@pytest.mark.parametrize(
    ("path", "status_code", "event"),
    [
        ("/health", 200, "http_request_completed"),
        ("/failure", 500, "http_request_failed"),
    ],
)
def test_request_id_matches_log(
    request_id_app: FastAPI,
    path: str,
    status_code: int,
    event: str,
) -> None:
    with (
        capture_logs(
            processors=[structlog.contextvars.merge_contextvars],
        ) as logs,
        patch(
            "opspilot.api.middleware.request_logging.logger",
            new=structlog.get_logger(),
        ),
        TestClient(
            request_id_app,
            raise_server_exceptions=False,
        ) as client,
    ):
        response = client.get(path)

    request_logs = [entry for entry in logs if entry["event"] == event]

    assert response.status_code == status_code
    assert len(request_logs) == 1
    assert request_logs[0]["request_id"] == response.headers["X-Request-ID"]


def test_concurrent_requests_have_isolated_contexts(
    request_id_app: FastAPI,
) -> None:
    async def run_requests() -> None:
        barrier = asyncio.Barrier(2)

        @request_id_app.get("/context")
        async def context() -> dict[str, str | None]:
            before = structlog.contextvars.get_contextvars().get("request_id")

            await barrier.wait()

            after = structlog.contextvars.get_contextvars().get("request_id")

            return {
                "before": before,
                "after": after,
            }

        transport = ASGITransport(app=request_id_app)

        async with (
            AsyncClient(
                transport=transport,
                base_url="http://testserver",
            ) as client,
            asyncio.timeout(5),
        ):
            first, second = await asyncio.gather(
                client.get("/context"),
                client.get("/context"),
            )

        for response in (first, second):
            assert response.status_code == 200

            request_id = response.headers["X-Request-ID"]

            assert UUID(request_id).version == 4
            assert response.json() == {
                "before": request_id,
                "after": request_id,
            }

        assert first.headers["X-Request-ID"] != second.headers["X-Request-ID"]

    asyncio.run(run_requests())


@pytest.mark.parametrize(
    ("path", "status_code"),
    [
        ("/health", 200),
        ("/failure", 500),
    ],
)
@pytest.mark.parametrize("has_parent_id", [False, True])
def test_request_context_is_restored(
    request_id_app: FastAPI,
    path: str,
    status_code: int,
    has_parent_id: bool,
) -> None:
    async def run_request() -> None:
        structlog.contextvars.unbind_contextvars("request_id")

        initial_context = {"probe": "preserve"}

        if has_parent_id:
            initial_context["request_id"] = "parent-request"

        with structlog.contextvars.bound_contextvars(
            **initial_context,
        ):
            before = structlog.contextvars.get_contextvars()

            transport = ASGITransport(
                app=request_id_app,
                raise_app_exceptions=False,
            )

            async with AsyncClient(
                transport=transport,
                base_url="http://testserver",
            ) as client:
                response = await client.get(path)

            assert response.status_code == status_code
            assert structlog.contextvars.get_contextvars() == before

    asyncio.run(run_request())
