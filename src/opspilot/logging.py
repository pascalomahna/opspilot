import logging
import sys

import structlog
from structlog.typing import EventDict, Processor, WrappedLogger


def _sanitize_exception(
    _logger: WrappedLogger,
    _method_name: str,
    event_dict: EventDict,
) -> EventDict:
    exc_info = event_dict.pop("exc_info", None)

    if exc_info is True:
        exc_info = sys.exc_info()

    if isinstance(exc_info, tuple) and len(exc_info) == 3:
        exc_info = exc_info[1]

    if isinstance(exc_info, BaseException):
        event_dict.setdefault("error_type", type(exc_info).__name__)

    event_dict.pop("stack_info", None)
    event_dict.pop("exception", None)

    return event_dict


def configure_logging(log_level: str = "INFO") -> None:
    level = logging.getLevelNamesMapping()[log_level.upper()]

    shared_processors: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
    ]

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            _sanitize_exception,
            structlog.processors.JSONRenderer(),
        ],
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)
    handler.setLevel(level)

    logging.basicConfig(
        level=level,
        handlers=[handler],
        force=True,
    )

    for logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uvicorn_logger = logging.getLogger(logger_name)

        for existing_handler in uvicorn_logger.handlers[:]:
            uvicorn_logger.removeHandler(existing_handler)

        uvicorn_logger.propagate = logger_name != "uvicorn.access"
        uvicorn_logger.disabled = logger_name == "uvicorn.access"
        uvicorn_logger.setLevel(logging.NOTSET)
