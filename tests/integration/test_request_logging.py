from unittest.mock import ANY, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from opspilot.api.middleware.request_logging import log_requests


@pytest.fixture
def logging_app() -> FastAPI:
    app = FastAPI()
    app.middleware("http")(log_requests)

    @app.post("/incidents/{incident_id}")
    def update_incident(incident_id: int) -> dict[str, int]:
        return {"id": incident_id}

    @app.get("/failure")
    def failure() -> None:
        raise RuntimeError("test-only-exception-message")

    return app


def test_successful_request_logging(logging_app: FastAPI) -> None:
    with (
        patch("opspilot.api.middleware.request_logging.logger") as logger,
        TestClient(logging_app) as client,
    ):
        response = client.post(
            "/incidents/12345",
            params={"token": "test-only-query"},
            headers={"Authorization": "Bearer test-only-token"},
            json={"description": "test-only-description"},
        )

    assert response.status_code == 200

    logger.info.assert_called_once_with(
        "http_request_completed",
        method="POST",
        path="/incidents/{incident_id}",
        status_code=200,
        duration_ms=ANY,
    )

    duration_ms = logger.info.call_args.kwargs["duration_ms"]

    assert isinstance(duration_ms, float)
    assert duration_ms >= 0

    logger.error.assert_not_called()


def test_unmatched_request_logging(logging_app: FastAPI) -> None:
    with (
        patch("opspilot.api.middleware.request_logging.logger") as logger,
        TestClient(logging_app) as client,
    ):
        response = client.get("/nonexistent")

    assert response.status_code == 404

    logger.info.assert_called_once_with(
        "http_request_completed",
        method="GET",
        path="unmatched",
        status_code=404,
        duration_ms=ANY,
    )

    logger.error.assert_not_called()


def test_failed_request_logging(logging_app: FastAPI) -> None:
    with (
        patch("opspilot.api.middleware.request_logging.logger") as logger,
        TestClient(
            logging_app,
            raise_server_exceptions=False,
        ) as client,
    ):
        response = client.get("/failure")

    assert response.status_code == 500

    logger.error.assert_called_once_with(
        "http_request_failed",
        method="GET",
        path="/failure",
        status_code=500,
        duration_ms=ANY,
        error_type="RuntimeError",
    )

    logger.info.assert_not_called()
