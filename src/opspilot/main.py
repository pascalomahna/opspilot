import structlog
from fastapi import FastAPI

from opspilot.api.applications import router as applications_router
from opspilot.api.incidents import router as incidents_router
from opspilot.api.middleware import log_requests
from opspilot.logging import configure_logging
from opspilot.settings import settings

app = FastAPI(
    title="OpsPilot API",
    version="0.1.0",
)

app.include_router(incidents_router)
app.include_router(applications_router)
app.middleware("http")(log_requests)


@app.get("/health", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ok"}


configure_logging(log_level=settings.log_level)

logger = structlog.get_logger(__name__)
logger.info("opspilot_initialized")
