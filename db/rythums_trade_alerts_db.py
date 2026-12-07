import os
from typing import Any

import psycopg2
from psycopg2 import sql
from psycopg2.extras import RealDictCursor


from dotenv import load_dotenv
from psycopg2.extras import RealDictCursor



load_dotenv()


conn = psycopg2.connect(
    host=os.getenv("DB_HOST", "localhost"),
    port=os.getenv("DB_PORT", "5432"),
    dbname=os.getenv("DB_NAME", "market_data"),
    user=os.getenv("DB_USER", "postgres"),
    password=os.getenv("DB_PASSWORD"),
)


TABLE = "rythums_trade_alerts"

# Columns that callers are allowed to set/update (whitelist)
ALERT_TREND_TYPES = ("BUY", "SELL")

INSERT_COLUMNS = [
    "instrument_id", "instrument_key", "alert_trend_type", "buy_signal", "sell_signal",
    "trend_condition", "entry_condition", "price_close_ltp", "sma20", "sma200",
    "buy_entry_zone", "sell_entry_zone", "is_active", "is_alerted",
]
UPDATABLE_COLUMNS = set(INSERT_COLUMNS)

INSERT_SQL = """
    INSERT INTO rythums_trade_alerts (
        instrument_id, instrument_key, alert_trend_type, buy_signal, sell_signal,
        trend_condition, entry_condition, price_close_ltp, sma20, sma200,
        buy_entry_zone, sell_entry_zone, is_active, is_alerted
    )
    VALUES (
        %(instrument_id)s, %(instrument_key)s, %(alert_trend_type)s, %(buy_signal)s, %(sell_signal)s,
        %(trend_condition)s, %(entry_condition)s, %(price_close_ltp)s, %(sma20)s, %(sma200)s,
        %(buy_entry_zone)s, %(sell_entry_zone)s, %(is_active)s, %(is_alerted)s
    )
    RETURNING *;
"""

# Inserts only if no active, non-deleted row exists today (IST) for this
# instrument_key with the SAME alert_trend_type. A different trend type
# (e.g. SELL after BUY) for the same instrument is allowed.
# The unique index uq_rythums_trade_alerts_active_per_day_type makes this safe
# under concurrent calls (ON CONFLICT DO NOTHING swallows the losing insert).
CREATE_IF_NO_ACTIVE_TODAY_SQL = """
    INSERT INTO rythums_trade_alerts (
        instrument_id, instrument_key, alert_trend_type, buy_signal, sell_signal,
        trend_condition, entry_condition, price_close_ltp, sma20, sma200,
        buy_entry_zone, sell_entry_zone, is_active, is_alerted
    )
    SELECT
        %(instrument_id)s, %(instrument_key)s, %(alert_trend_type)s, %(buy_signal)s, %(sell_signal)s,
        %(trend_condition)s, %(entry_condition)s, %(price_close_ltp)s, %(sma20)s, %(sma200)s,
        %(buy_entry_zone)s, %(sell_entry_zone)s, %(is_active)s, %(is_alerted)s
    WHERE NOT EXISTS (
        SELECT 1
        FROM rythums_trade_alerts
        WHERE instrument_key = %(instrument_key)s
          AND alert_trend_type = %(alert_trend_type)s
          AND is_active = TRUE
          AND deleted_at IS NULL
          AND (created_at AT TIME ZONE 'Asia/Kolkata')::date
              = (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date
    )
    ON CONFLICT DO NOTHING
    RETURNING *;
"""

GET_BY_ID_SQL = """
    SELECT *
    FROM rythums_trade_alerts
    WHERE id = %s
      AND deleted_at IS NULL;
"""

LIST_SQL = """
    SELECT *
    FROM rythums_trade_alerts
    WHERE deleted_at IS NULL
    ORDER BY created_at DESC
    LIMIT %s OFFSET %s;
"""

FETCH_SQL = """
    SELECT *
    FROM rythums_trade_alerts
    WHERE is_active = TRUE
      AND is_alerted = FALSE
      AND deleted_at IS NULL
    ORDER BY created_at;
"""

MARK_ALERTED_SQL = """
    UPDATE rythums_trade_alerts
    SET is_alerted = TRUE,
        updated_at = CURRENT_TIMESTAMP
    WHERE id = ANY(%s)
      AND deleted_at IS NULL;
"""

SOFT_DELETE_SQL = """
    UPDATE rythums_trade_alerts
    SET deleted_at = CURRENT_TIMESTAMP,
        is_active = FALSE,
        updated_at = CURRENT_TIMESTAMP
    WHERE id = %s
      AND deleted_at IS NULL;
"""

HARD_DELETE_SQL = "DELETE FROM rythums_trade_alerts WHERE id = %s;"


def _normalize_trend_type(value: Any) -> str:
    trend = str(value).strip().upper()
    if trend not in ALERT_TREND_TYPES:
        raise ValueError(f"alert_trend_type must be one of {ALERT_TREND_TYPES}, got {value!r}")
    return trend


def _build_params(data: dict[str, Any]) -> dict[str, Any]:
    if "alert_trend_type" not in data:
        raise ValueError("alert_trend_type is required (BUY or SELL)")
    params = {
        "instrument_id": None,
        "buy_signal": False,
        "sell_signal": False,
        "trend_condition": False,
        "entry_condition": False,
        "sell_entry_zone": None,
        "is_active": True,
        "is_alerted": False,
        **data,
    }
    params["alert_trend_type"] = _normalize_trend_type(params["alert_trend_type"])
    return params


# ---------- CREATE ----------
def create_signal(data: dict[str, Any]) -> dict:
    params = _build_params(data)
    with conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(INSERT_SQL, params)
            return cur.fetchone()


def create_signal_if_no_active_today(data: dict[str, Any]) -> dict | None:
    """Create an alert unless an active one already exists today for the same
    instrument_key and alert_trend_type. An alert with a different trend type
    (BUY vs SELL) is still created. Returns the new row, or None if skipped."""
    params = _build_params(data)
    with conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(CREATE_IF_NO_ACTIVE_TODAY_SQL, params)
            return cur.fetchone()


# ---------- READ ----------
def get_signal_by_id(signal_id: int) -> dict | None:
    with conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(GET_BY_ID_SQL, (signal_id,))
            return cur.fetchone()


def list_signals(limit: int = 100, offset: int = 0) -> list[dict]:
    with conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(LIST_SQL, (limit, offset))
            return cur.fetchall()


def fetch_pending_signals() -> list[dict]:
    with conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(FETCH_SQL)
            return cur.fetchall()


# ---------- UPDATE ----------
def update_signal(signal_id: int, fields: dict[str, Any]) -> dict | None:
    invalid = set(fields) - UPDATABLE_COLUMNS
    if invalid:
        raise ValueError(f"Cannot update columns: {sorted(invalid)}")
    if not fields:
        raise ValueError("No fields provided to update")
    if "alert_trend_type" in fields:
        fields = {**fields, "alert_trend_type": _normalize_trend_type(fields["alert_trend_type"])}

    assignments = [
        sql.SQL("{} = {}").format(sql.Identifier(col), sql.Placeholder(col))
        for col in fields
    ]
    assignments.append(sql.SQL("updated_at = CURRENT_TIMESTAMP"))

    query = sql.SQL(
        "UPDATE {table} SET {assignments} "
        "WHERE id = {id} AND deleted_at IS NULL RETURNING *"
    ).format(
        table=sql.Identifier(TABLE),
        assignments=sql.SQL(", ").join(assignments),
        id=sql.Placeholder("_signal_id"),
    )

    with conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(query, {**fields, "_signal_id": signal_id})
            return cur.fetchone()


def mark_signals_alerted(signal_ids: list[int]) -> int:
    if not signal_ids:
        return 0
    with conn:
        with conn.cursor() as cur:
            cur.execute(MARK_ALERTED_SQL, (signal_ids,))
            return cur.rowcount


# ---------- DELETE ----------
def soft_delete_signal(signal_id: int) -> bool:
    with conn:
        with conn.cursor() as cur:
            cur.execute(SOFT_DELETE_SQL, (signal_id,))
            return cur.rowcount > 0


def hard_delete_signal(signal_id: int) -> bool:
    with conn:
        with conn.cursor() as cur:
            cur.execute(HARD_DELETE_SQL, (signal_id,))
            return cur.rowcount > 0