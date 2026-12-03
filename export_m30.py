import os
import sys
import duckdb

# ==============================================================================
# DUCKDB M30 EXPORT CONFIGURATION
# ==============================================================================
DB_FILE = "quant_vault.duckdb"
TABLE_NAME = "master_data"
OUTPUT_PARQUET = "m30_export.parquet"
SYMBOLS = ("US100.cash", "XAUUSD", "USOIL.cash", "BTCUSD")
REQUIRED_COLUMNS = ("timestamp", "open", "high", "low", "close", "volume")
# ==============================================================================


def export_m30_parquet() -> None:
    if not os.path.exists(DB_FILE):
        print(f"[CRITICAL ERROR] '{DB_FILE}' not found. Run 'python duckdb_ingest.py' first.")
        sys.exit(1)

    con = duckdb.connect(DB_FILE, read_only=True)
    try:
        tables = [row[0] for row in con.execute("SHOW TABLES").fetchall()]
        if TABLE_NAME not in tables:
            print(f"[CRITICAL ERROR] Table '{TABLE_NAME}' not found in '{DB_FILE}'. Available: {tables}")
            sys.exit(1)

        cols = [c[0] for c in con.execute(f"DESCRIBE {TABLE_NAME}").fetchall()]
        col_lookup = {c.lower(): c for c in cols}

        sym_col = col_lookup.get("symbol")
        if not sym_col:
            print(f"[CRITICAL ERROR] Symbol column missing in '{TABLE_NAME}'. Available columns: {cols}")
            sys.exit(1)

        missing_cols = [req for req in REQUIRED_COLUMNS if req not in col_lookup]
        if missing_cols:
            print(f"[CRITICAL ERROR] Missing required columns in '{TABLE_NAME}': {missing_cols}")
            sys.exit(1)

        ts_col = col_lookup["timestamp"]
        open_col = col_lookup["open"]
        high_col = col_lookup["high"]
        low_col = col_lookup["low"]
        close_col = col_lookup["close"]
        vol_col = col_lookup["volume"]

        symbols_sql = ", ".join(f"'{s}'" for s in SYMBOLS)
        query = f"""
        COPY (
            SELECT
                {sym_col} AS symbol,
                time_bucket(INTERVAL 30 MINUTE, {ts_col}) AS bar_time,
                first({open_col} ORDER BY {ts_col}) AS open,
                max({high_col}) AS high,
                min({low_col}) AS low,
                last({close_col} ORDER BY {ts_col}) AS close,
                sum({vol_col}) AS volume
            FROM {TABLE_NAME}
            WHERE {sym_col} IN ({symbols_sql})
            GROUP BY {sym_col}, bar_time
            ORDER BY {sym_col}, bar_time
        ) TO '{OUTPUT_PARQUET}' (FORMAT PARQUET, COMPRESSION ZSTD);
        """

        print(f"[EXPORT] Aggregating M30 OHLCV bars from '{DB_FILE}.{TABLE_NAME}'...")
        con.execute("SET TimeZone = 'UTC';")
        con.execute(query)

        if not os.path.exists(OUTPUT_PARQUET) or os.path.getsize(OUTPUT_PARQUET) == 0:
            print(f"[CRITICAL ERROR] Export produced an empty or missing file: '{OUTPUT_PARQUET}'")
            sys.exit(1)

        row_count, min_ts, max_ts = con.execute(
            f"SELECT COUNT(*), MIN(bar_time), MAX(bar_time) FROM read_parquet('{OUTPUT_PARQUET}')"
        ).fetchone()
        size_mb = os.path.getsize(OUTPUT_PARQUET) / (1024 * 1024)

        print(f"[SUCCESS] Exported {row_count:,} M30 bars -> {OUTPUT_PARQUET} ({size_mb:.2f} MB)")
        print(f"[RANGE]   {min_ts}  -->  {max_ts}")
    except Exception as e:
        print(f"[CRITICAL ERROR DURING EXPORT]: {e}")
        raise
    finally:
        con.close()


if __name__ == "__main__":
    export_m30_parquet()