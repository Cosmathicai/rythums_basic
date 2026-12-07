import csv
import io
import requests
from psycopg2.extras import execute_values
import os
from dotenv import load_dotenv
import psycopg2


load_dotenv()

CSV_URL = "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv"
# Alternative: https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv

UPSERT_SQL = """
    INSERT INTO instrument_master (
        asset_class_id, exchange, trading_symbol, instrument_name,
        isin, lot_size, tick_size
    )
    VALUES %s
    ON CONFLICT (exchange, trading_symbol)
    DO UPDATE SET
        instrument_name = EXCLUDED.instrument_name,
        isin            = EXCLUDED.isin,
        is_active       = TRUE;
"""
conn = psycopg2.connect(
    host=os.getenv("DB_HOST", "localhost"),
    port=os.getenv("DB_PORT", "5432"),
    dbname=os.getenv("DB_NAME", "market_data"),
    user=os.getenv("DB_USER", "postgres"),
    password=os.getenv("DB_PASSWORD"),
)

def load_nifty500():
    resp = requests.get(CSV_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    resp.raise_for_status()
    reader = csv.DictReader(io.StringIO(resp.text))

    with conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM asset_class_master WHERE code = 'EQUITY'")
            equity_id = cur.fetchone()[0]

            rows = [
                (equity_id, "NSE", r["Symbol"].strip(), r["Company Name"].strip(),
                 r["ISIN Code"].strip(), 1, 0.05)
                for r in reader
            ]
            execute_values(cur, UPSERT_SQL, rows)
    print(f"Upserted {len(rows)} instruments")


if __name__ == "__main__":
    try:
        load_nifty500()
    finally:
        conn.close()