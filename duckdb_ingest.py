"""
Module: DuckDB Parquet Ingestion & UTC Alignment Engine
File Name: duckdb_ingest.py
Role: Pure DuckDB Parquet Ingest Engine (Zero Pandas/PyArrow Dependencies)
Directives: Zero-Boilerplate, Verbatim Complete-File Rule, Passive Defensive Programming
"""
import os
import sys
import duckdb

# ==============================================================================
# DUCKDB INGESTION CONFIGURATION — CHANGE THIS BLOCK ONLY
# ==============================================================================
SOURCE_PARQUET_FILE = "Macro_COT_Sentiment_Master.parquet"
DUCKDB_OUTPUT_FILE  = "quant_vault.duckdb"
TABLE_NAME          = "master_data"
# ==============================================================================


def _print_duckdb_table(res):
    """Formats DuckDB query results using pure standard library string alignment."""
    if res is None or res.description is None:
        print("[EMPTY RESULT]")
        return

    cols = [d[0] for d in res.description]
    rows = res.fetchall()

    if not rows:
        print(" | ".join(cols))
        print("[0 ROWS RETURNED]")
        return

    col_widths = [len(str(c)) for c in cols]
    for row in rows:
        for i, val in enumerate(row):
            col_widths[i] = max(col_widths[i], len(str(val)))

    header = "  ".join(str(cols[i]).ljust(col_widths[i]) for i in range(len(cols)))
    sep = "  ".join("-" * col_widths[i] for i in range(len(cols)))
    
    print(header)
    print(sep)
    for row in rows:
        print("  ".join(str(row[i]).ljust(col_widths[i]) for i in range(len(row))))


def run_duckdb_ingest():
    print("======================================================================")
    print("          IGNITING DUCKDB HIGH-SPEED PARQUET INGESTION ENGINE         ")
    print("======================================================================")

    if not os.path.exists(SOURCE_PARQUET_FILE):
        print(f"[CRITICAL ERROR] Source file '{SOURCE_PARQUET_FILE}' not found in root directory.")
        sys.exit(1)

    print(f"[INGEST] Connecting to DuckDB Vault: {DUCKDB_OUTPUT_FILE}")
    conn = duckdb.connect(DUCKDB_OUTPUT_FILE)

    try:
        # 1. Fetch raw first row timestamp for validation prior to transformation
        raw_sample_query = f"SELECT timestamp FROM read_parquet('{SOURCE_PARQUET_FILE}') LIMIT 1"
        raw_sample = conn.execute(raw_sample_query).fetchone()
        raw_timestamp_val = raw_sample[0] if raw_sample else "N/A"

        # 2. Enforce UTC timezone session context & Idempotent rebuild
        print(f"[INGEST] Dropping existing table if present: '{TABLE_NAME}'...")
        conn.execute(f"DROP TABLE IF EXISTS {TABLE_NAME}")

        print(f"[INGEST] Executing UTC-strip ingestion from '{SOURCE_PARQUET_FILE}'...")
        conn.execute("SET TimeZone = 'UTC';")

        ingest_query = f"""
        CREATE TABLE {TABLE_NAME} AS
        SELECT
            timestamp AT TIME ZONE 'UTC' AS timestamp,
            * EXCLUDE (timestamp)
        FROM read_parquet('{SOURCE_PARQUET_FILE}');
        """
        conn.execute(ingest_query)

        # 3. Fetch corrected first row timestamp for validation
        corrected_sample_query = f"SELECT timestamp FROM {TABLE_NAME} LIMIT 1"
        corrected_sample = conn.execute(corrected_sample_query).fetchone()
        corrected_timestamp_val = corrected_sample[0] if corrected_sample else "N/A"

        # 4. UTC Correction Validation Output
        print("\n----------------------------------------------------------------------")
        print("                 UTC TIMESTAMP ALIGNMENT VALIDATION                    ")
        print("----------------------------------------------------------------------")
        print(f"Raw stored instant (first row): {raw_timestamp_val}")
        print(f"Corrected UTC timestamp (first row): {corrected_timestamp_val}")
        print("----------------------------------------------------------------------\n")

        # 5. Print Schema Table
        print("======================================================================")
        print(f"                   SCHEMA DEFINITION: {TABLE_NAME}                   ")
        print("======================================================================")
        schema_res = conn.execute(f"DESCRIBE {TABLE_NAME}")
        _print_duckdb_table(schema_res)
        print("======================================================================\n")

        # 6. Required Summary Outputs (In Exact Specified Order)
        print("======================================================================")
        print("                     INGESTION SUMMARY METRICS                        ")
        print("======================================================================")

        # Output 1: Row count
        row_count = conn.execute(f"SELECT COUNT(*) FROM {TABLE_NAME}").fetchone()[0]
        print(f"\n1. ROW COUNT: {row_count:,}")

        # Output 2: Date range
        min_date, max_date = conn.execute(f"SELECT MIN(timestamp), MAX(timestamp) FROM {TABLE_NAME}").fetchone()
        print(f"\n2. DATE RANGE: {min_date}  -->  {max_date}")

        # Output 3: Symbol inventory (handles 'Symbol' or 'symbol' dynamically)
        table_cols = [col[0] for col in conn.execute(f"DESCRIBE {TABLE_NAME}").fetchall()]
        symbol_col = "Symbol" if "Symbol" in table_cols else ("symbol" if "symbol" in table_cols else None)

        print(f"\n3. SYMBOL INVENTORY:")
        if symbol_col:
            symbol_res = conn.execute(f"SELECT {symbol_col} AS Symbol, COUNT(*) AS Count FROM {TABLE_NAME} GROUP BY {symbol_col} ORDER BY {symbol_col}")
            _print_duckdb_table(symbol_res)
        else:
            print("[WARNING] Neither 'Symbol' nor 'symbol' column located in schema.")

        # Output 4: Head rows
        print("\n4. HEAD ROWS (First 5 Records):")
        head_res = conn.execute(f"SELECT * FROM {TABLE_NAME} LIMIT 5")
        _print_duckdb_table(head_res)

        print("\n======================================================================")
        print(f"[SUCCESS] DuckDB ingestion complete. Vault saved: {DUCKDB_OUTPUT_FILE}")
        print("======================================================================\n")

    except Exception as e:
        print(f"\n[CRITICAL ERROR DURING INGESTION]: {e}")
        raise e
    finally:
        conn.close()


if __name__ == "__main__":
    run_duckdb_ingest()