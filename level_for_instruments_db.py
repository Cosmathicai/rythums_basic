from datetime import date
from decimal import Decimal
from psycopg2.extras import RealDictCursor
import psycopg2
import os
from dotenv import load_dotenv

load_dotenv()


conn = psycopg2.connect(
    host=os.getenv("DB_HOST", "localhost"),
    port=os.getenv("DB_PORT", "5432"),
    dbname=os.getenv("DB_NAME", "market_data"),
    user=os.getenv("DB_USER", "postgres"),
    password=os.getenv("DB_PASSWORD"),
)

INSERT_LEVEL_SQL = """
    INSERT INTO level_for_instruments (
        exchange, trading_symbol, instrument_mst_id,
        previous_trading_date, previous_high, previous_low,
        today_date, today_open, instrument_name, is_processed, is_active
    )
    VALUES (
        %(exchange)s, %(trading_symbol)s, %(instrument_mst_id)s,
        %(previous_trading_date)s, %(previous_high)s, %(previous_low)s,
        %(today_date)s, %(today_open)s, %(instrument_name)s, %(is_processed)s, %(is_active)s
    )
    ON CONFLICT (exchange, trading_symbol, today_date)
    DO UPDATE SET
        instrument_mst_id     = EXCLUDED.instrument_mst_id,
        previous_trading_date = EXCLUDED.previous_trading_date,
        previous_high         = EXCLUDED.previous_high,
        previous_low          = EXCLUDED.previous_low,
        today_open            = EXCLUDED.today_open
    RETURNING id, created_at;
"""

FETCH_LEVEL_SQL = """
    SELECT *
    FROM level_for_instruments
    WHERE exchange = %s
      AND trading_symbol = %s
      AND today_date = %s;
"""

FETCH_LATEST_SQL = """
    SELECT *
    FROM level_for_instruments
    WHERE exchange = %s
      AND trading_symbol = %s
    ORDER BY today_date DESC
    LIMIT 1;
"""

FETCH_BY_DATE_SQL = """
    SELECT *
    FROM level_for_instruments
    WHERE today_date = %s
    ORDER BY exchange, trading_symbol;
"""

FETCH_PENDING_LEVELS_SQL = """
    SELECT *
    FROM level_for_instruments
    WHERE is_active = TRUE
      AND is_processed = FALSE
    ORDER BY today_date, exchange, trading_symbol;
"""



def insert_level(data: dict):
    with conn:
        with conn.cursor() as cur:
            cur.execute(INSERT_LEVEL_SQL, data)
            return cur.fetchone()


def fetch_level(exchange: str, trading_symbol: str, on_date: date) -> dict | None:
    with conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(FETCH_LEVEL_SQL, (exchange, trading_symbol, on_date))
            return cur.fetchone()


def fetch_latest_level(exchange: str, trading_symbol: str) -> dict | None:
    with conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(FETCH_LATEST_SQL, (exchange, trading_symbol))
            return cur.fetchone()


def fetch_levels_for_date(on_date: date) -> list[dict]:
    with conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(FETCH_BY_DATE_SQL, (on_date,))
            return cur.fetchall()


def fetch_pending_levels() -> list[dict]:
    with conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(FETCH_PENDING_LEVELS_SQL)
            return cur.fetchall()


def mark_levels_processed(ids: list[int]):
    with conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE level_for_instruments SET is_processed = TRUE WHERE id = ANY(%s)",
                (ids,),
            )



if __name__ == "__main__":
    try:
        row = {
            "exchange": "NSE",
            "trading_symbol": "NIFTY 50",
            "instrument_mst_id": "1",
            "previous_trading_date": date(2026, 10, 22),
            "previous_high": Decimal("22785.0"),
            "previous_low": Decimal("22554.85"),
            "today_date": date(2026, 10, 23),
            "today_open": Decimal("22742.2"),
        }

        new_id, created_at = insert_level(row)
        print(f"Saved level id={new_id} at {created_at}")

        level = fetch_level("NSE", "NIFTY 50", date(2026, 10, 23))
        print(level)

        for r in fetch_levels_for_date(date(2026, 10, 23)):
            print(r["trading_symbol"], r["previous_high"], r["previous_low"], r["today_open"])
    finally:
        conn.close()