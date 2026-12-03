import argparse
import json
import os
import sys
import duckdb

# ==============================================================================
# DUCKDB M30 EXPORT CONFIGURATION
# ==============================================================================
DB_FILE = "quant_vault.duckdb"
TABLE_NAME = "master_data"
OUTPUT_PARQUET = "m30_export.parquet"
DEFAULT_REGISTRY = "instruments.json"
REQUIRED_COLUMNS = ("timestamp", "open", "high", "low", "close", "volume")
# ==============================================================================

# NOTE (master plan v2.4, Step 20): the instruments to export are read from
# instruments.json — there is no hardcoded SYMBOLS list in this file. The
# registry is the only source of truth for the instrument list (Section
# 3.10): adding an instrument to instruments.json alone is enough for it to
# be included in the export. The Symbol column in master_data holds each
# instrument's db_symbol, so the export filters on db_symbol, not on the
# registry key (e.g. US100.cash is stored as NAS100).
#
# This step changes only where the instrument list comes from. The export
# still reads the legacy master_data table (Symbol + volume columns); moving
# it to the per-instrument tables is a separate step for later, after
# master_data is dropped.


def _load_export_symbols(registry_path):
    """Return [(instrument_id, db_symbol)] for every instrument in the registry.

    Sorted by instrument id so the export order is deterministic.
    """
    with open(registry_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    instruments = data.get("instruments", {})
    if not isinstance(instruments, dict) or not instruments:
        raise ValueError("Registry %r has no instruments" % registry_path)
    return [
        (instrument_id, entry.get("db_symbol", instrument_id))
        for instrument_id, entry in sorted(instruments.items())
    ]


def export_m30_parquet(db_file=DB_FILE, table_name=TABLE_NAME,
                       output_parquet=OUTPUT_PARQUET,
                       registry_path=DEFAULT_REGISTRY) -> None:
    if not os.path.exists(db_file):
        print(f"[CRITICAL ERROR] '{db_file}' not found. Run 'python duckdb_ingest.py' first.")
        sys.exit(1)

    symbols = _load_export_symbols(registry_path)
    print(f"[EXPORT] Instruments from registry ({registry_path}): "
          f"{', '.join(i for i, _ in symbols)}")

    con = duckdb.connect(db_file, read_only=True)
    try:
        tables = [row[0] for row in con.execute("SHOW TABLES").fetchall()]
        if table_name not in tables:
            print(f"[CRITICAL ERROR] Table '{table_name}' not found in '{db_file}'. Available: {tables}")
            sys.exit(1)

        cols = [c[0] for c in con.execute(f"DESCRIBE {table_name}").fetchall()]
        col_lookup = {c.lower(): c for c in cols}

        sym_col = col_lookup.get("symbol")
        if not sym_col:
            print(f"[CRITICAL ERROR] Symbol column missing in '{table_name}'. Available columns: {cols}")
            sys.exit(1)

        missing_cols = [req for req in REQUIRED_COLUMNS if req not in col_lookup]
        if missing_cols:
            print(f"[CRITICAL ERROR] Missing required columns in '{table_name}': {missing_cols}")
            sys.exit(1)

        ts_col = col_lookup["timestamp"]
        open_col = col_lookup["open"]
        high_col = col_lookup["high"]
        low_col = col_lookup["low"]
        close_col = col_lookup["close"]
        vol_col = col_lookup["volume"]

        symbols_sql = ", ".join(f"'{db_sym}'" for _, db_sym in symbols)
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
            FROM {table_name}
            WHERE {sym_col} IN ({symbols_sql})
            GROUP BY {sym_col}, bar_time
            ORDER BY {sym_col}, bar_time
        ) TO '{output_parquet}' (FORMAT PARQUET, COMPRESSION ZSTD);
        """

        print(f"[EXPORT] Aggregating M30 OHLCV bars from '{db_file}.{table_name}'...")
        con.execute("SET TimeZone = 'UTC';")
        con.execute(query)

        if not os.path.exists(output_parquet) or os.path.getsize(output_parquet) == 0:
            print(f"[CRITICAL ERROR] Export produced an empty or missing file: '{output_parquet}'")
            sys.exit(1)

        row_count, min_ts, max_ts = con.execute(
            f"SELECT COUNT(*), MIN(bar_time), MAX(bar_time) FROM read_parquet('{output_parquet}')"
        ).fetchone()
        size_mb = os.path.getsize(output_parquet) / (1024 * 1024)

        print(f"[SUCCESS] Exported {row_count:,} M30 bars -> {output_parquet} ({size_mb:.2f} MB)")
        print(f"[RANGE]   {min_ts}  -->  {max_ts}")
    except Exception as e:
        print(f"[CRITICAL ERROR DURING EXPORT]: {e}")
        raise
    finally:
        con.close()


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Aggregate M1 bars from the master_data table into M30 "
                    "OHLCV bars. The instruments exported come from "
                    "instruments.json, not from a hardcoded list.")
    parser.add_argument("--db", default=DB_FILE,
                        help="DuckDB database file (default: %(default)s)")
    parser.add_argument("--table", default=TABLE_NAME,
                        help="Source table (default: %(default)s)")
    parser.add_argument("--output", default=OUTPUT_PARQUET,
                        help="Output .parquet file (default: %(default)s)")
    parser.add_argument("--registry", default=DEFAULT_REGISTRY,
                        help="instruments.json registry file (default: %(default)s)")
    args = parser.parse_args(argv)
    export_m30_parquet(db_file=args.db, table_name=args.table,
                       output_parquet=args.output,
                       registry_path=args.registry)


if __name__ == "__main__":
    main()
