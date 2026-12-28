"""Small security primitives shared by the GUI; no credentials or user values in logs."""
import json
import logging
from datetime import datetime, timezone

MAX_SEARCH_LENGTH = 256
# pg_catalog before writable objects; pg_temp deliberately last.
GUI_CONNECTION_OPTIONS = (
    "-c search_path=pg_catalog,public,pg_temp "
    "-c statement_timeout=60000 -c lock_timeout=5000 "
    "-c idle_in_transaction_session_timeout=60000"
)


def literal_contains(text):
    """Treat user-entered wildcards and escapes literally in PostgreSQL ILIKE."""
    if len(text) > MAX_SEARCH_LENGTH:
        raise ValueError("search term too long")
    return "%" + text.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"


def csv_safe(value):
    """Keep numeric types unchanged; neutralize text formulas without changing stored data."""
    if isinstance(value, str):
        stripped = value.lstrip()
        if value.startswith(("\t", "\r", "\n")) or stripped.startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")):
            return "'" + value
    return value


def db_failure(event, error):
    """Bounded, one-line JSON; never interpolate SQL, parameters or exception text."""
    allowed = {"gui_connect", "gui_query", "gui_fetch", "gui_operator"}
    if event not in allowed:
        raise ValueError("unsupported event")
    code = getattr(error, "pgcode", None)
    if not isinstance(code, str) or len(code) != 5 or not code.isascii() or not code.isalnum():
        code = None
    logging.getLogger("taxi.security").warning(json.dumps({
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event": event, "result": "failure", "sqlstate": code,
    }, ensure_ascii=True, separators=(",", ":")))
