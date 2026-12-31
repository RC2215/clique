import logging
import os
import sys
from os import PathLike
from typing import Any, ClassVar, TextIO

from click import FileError

_handlers: list[logging.Handler] = []


def isatty(stream: TextIO) -> bool:
    try:
        return stream.isatty()
    except Exception:
        return False


class BaseFormatter(logging.Formatter):
    default_msec_format = '%s.%03d'
    default_record_format = '%(asctime)s | %(levelname)s | %(name)s.%(funcName)s:%(lineno)d | %(message)s'

    def __init__(self, fmt: str | None = None, *args: Any, **kwargs: Any) -> None:
        fmt = self.default_record_format if fmt is None else fmt
        super().__init__(fmt, *args, **kwargs)


class ColoredStreamFormatter(BaseFormatter):
    DEFAULT = '\x1b[39m'
    GREY = '\x1b[90m'
    YELLOW = '\x1b[33m'
    RED = '\x1b[31m'
    BOLD_RED = '\x1b[31;1m'
    RESET = '\x1b[0m'

    COLORS_MAP: ClassVar[dict[int, str]] = {
        logging.DEBUG: GREY,
        logging.INFO: DEFAULT,
        logging.WARNING: YELLOW,
        logging.ERROR: RED,
        logging.CRITICAL: BOLD_RED,
    }

    def format(self, record: logging.LogRecord) -> str:
        formatted = super().format(record)
        return self.COLORS_MAP.get(record.levelno, '') + formatted + self.RESET


def set_logger(level: int, stream: TextIO | None = None, file_path: str | PathLike[str] | None = None) -> None:
    """
    Configure the root logger for the entire application.
    Note: This function is intended to be called at the application's entry point.
          Repeated calls replace the handlers added by the previous call.

    :param level: Logging level applied to the logger and all handlers.
    :param stream: Text stream for console logging. Defaults to ``sys.stderr``.
    :param file_path: Path to a log file. If provided, a file handler is added in append mode.
    """
    logger = logging.getLogger()
    logger.setLevel(level)

    for existing_handler in _handlers:
        logger.removeHandler(existing_handler)
        existing_handler.close()
    _handlers.clear()

    stream = stream if stream is not None else sys.stderr
    handler = logging.StreamHandler(stream)
    handler.setLevel(level)
    use_colors = isatty(stream) and not os.environ.get('NO_COLOR')
    handler.setFormatter(ColoredStreamFormatter() if use_colors else BaseFormatter())

    logger.addHandler(handler)
    _handlers.append(handler)

    if file_path:
        try:
            file_handler = logging.FileHandler(file_path, encoding='utf-8')
        except OSError as e:
            raise FileError(str(file_path), hint=e.strerror) from e
        file_handler.setLevel(level)
        file_handler.setFormatter(BaseFormatter())

        logger.addHandler(file_handler)
        _handlers.append(file_handler)
