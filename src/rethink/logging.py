import os

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

os.environ["LOGURU_LEVEL"] = LOG_LEVEL

from loguru import logger  # noqa: E402

logger.remove()
logger.add("rethink.log", level=LOG_LEVEL)

__all__ = ["logger"]