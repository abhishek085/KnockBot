"""One logging setup: the console, plus a rotating file at logs/knockbot.log in the data folder (5 files of 2 MB).

INFO     changes made through the API, runs, model calls, tool calls, knocks and your answers
WARNING  the model or the browser failed, or a request was refused
ERROR    a crash, with its traceback
DEBUG    the UI's own reads too (KNOCKBOT_LOG_LEVEL=DEBUG)

Chats, page text, file contents, form values and the model key are never logged.
"""
import logging
import logging.handlers
import os
from pathlib import Path

FORMAT = "%(asctime)s %(levelname)-7s %(name)s %(message)s"


def setup_logging(data):
    path = Path(data) / "logs" / "knockbot.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger("knockbot")
    level = os.environ.get("KNOCKBOT_LOG_LEVEL", "INFO").upper()
    root.setLevel(level if level in ("DEBUG", "INFO", "WARNING", "ERROR") else "INFO")
    root.propagate = False
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()
    for handler in (logging.StreamHandler(),
                    logging.handlers.RotatingFileHandler(path, maxBytes=2_000_000, backupCount=4, encoding="utf-8")):
        handler.setFormatter(logging.Formatter(FORMAT))
        root.addHandler(handler)
    return path
