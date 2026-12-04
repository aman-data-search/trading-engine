"""
Module A: Core Data Flow - High-Frequency M1 Stateful Stream Resampling Engine
File Name: data_handler.py
Role: Accumulates 1-Minute Ticks into Multi-Timeframe Candles (1m, 5m, 15m, 30m, 1h, 4h, 1d)
Directives: Zero-Boilerplate, Verbatim Complete-File Rule, Look-Ahead Bias Prevention

Stage 2 (Step 5) adds the split-aware data loader: SplitAwareDataLoader
serves sandbox and validation data on request, and refuses holdout data
until data_split.py unlocks it once. It loads OHLC + timestamp only, from
the per-instrument DuckDB table named in instruments.json (Section 3.11) —
no volume column, no macro / COT / sentiment columns.

Volume (Section 3.12): this file no longer accumulates or returns volume.
process_minute_tick keeps its m1_volume parameter (ignored) only because
main.py still passes it by keyword in 4 places, and the output vector
keeps a "volume": 0.0 key only because main.py still reads it — both are
removed with their callers in Steps 7 (trading_engine.py) and 9 (main.py).
The current_volume attribute is likewise retained only because
trading_engine.py still increments it directly; Step 7 removes that.
"""
import json
import os

import pandas as pd
import numpy as np

import data_split


class HoldoutUnavailableError(RuntimeError):
    """Base error for any refused holdout read."""


class HoldoutLockedError(HoldoutUnavailableError):
    """Holdout was requested before it was unlocked (still locked)."""


class HoldoutUsedError(HoldoutUnavailableError):
    """Holdout was requested after its one allowed read (already used)."""


class StatefulStreamResampler:
    def __init__(self, target_timeframe="4h"):
        """
        Stateful time-series data accumulator. 
        Ingests M1 ticks and builds higher timeframe bars on an event-driven basis
        to eliminate look-ahead bias completely.
        """
        self.target_timeframe = target_timeframe.lower().strip()
        self.reset_accumulator()
        
    def reset_accumulator(self):
        self.current_open = None
        self.current_high = -np.inf
        self.current_low = np.inf
        self.current_close = None
        # Retained only because trading_engine.py still increments it directly;
        # this class no longer accumulates volume itself. Removed in Step 7.
        self.current_volume = 0.0
        
    def _check_boundary_condition(self, timestamp_val):
        """
        Evaluates structural candle bar completion based strictly on Broker Server Time boundaries
        for 1-minute incoming data stream ticks.
        """
        tf = self.target_timeframe
        if tf in ["1m", "1min"]:
            return True
            
        dt = pd.to_datetime(timestamp_val)
        
        if tf in ["5m", "5min"]:
            return dt.minute % 5 == 0
            
        elif tf in ["15m", "15min"]:
            return dt.minute % 15 == 0

        elif tf in ["30m", "30min"]:
            return dt.minute % 30 == 0
            
        elif tf in ["1h", "1hour", "60m"]:
            return dt.minute == 0

        elif tf in ["2h", "2hour", "120m"]:
            return dt.minute == 0 and dt.hour % 2 == 0
            
        elif tf in ["4h", "4hour", "240m"]:
            return dt.minute == 0 and dt.hour % 4 == 0
            
        elif tf in ["1d", "1day", "daily"]:
            return dt.minute == 0 and dt.hour == 0

        # Generic minute interval fallback (e.g. 10m, 45m)
        if tf.endswith("m") or tf.endswith("min"):
            num_str = tf.replace("min", "").replace("m", "")
            if num_str.isdigit():
                m_val = int(num_str)
                if 0 < m_val <= 60:
                    return dt.minute % m_val == 0
            
        raise ValueError(f"Unsupported target strategy timeframe: {self.target_timeframe}")

    def process_minute_tick(self, timestamp_val, m1_open, m1_high, m1_low, m1_close, m1_atr, m1_volume=0.0):
        """
        Processes a single M1 row vector. Accumulates rolling progress indicators dynamically.

        OHLC + timestamp only (Section 3.12): volume is no longer accumulated
        or returned. ``m1_volume`` is accepted and ignored — main.py still
        passes it by keyword; the parameter is removed with its callers in
        Steps 7 and 9. The "volume" key in the output is a compatibility
        shim, always 0.0; main.py stops reading it in Step 9.
        """
        if self.current_open is None:
            self.current_open = m1_open
            
        self.current_high = max(self.current_high, m1_high)
        self.current_low = min(self.current_low, m1_low)
        self.current_close = m1_close
        
        is_complete = self._check_boundary_condition(timestamp_val)
        
        output_vector = {
            "timestamp": timestamp_val,
            "open": self.current_open,
            "high": self.current_high,
            "low": self.current_low,
            "close": self.current_close,
            "volume": 0.0,
            "ATR": m1_atr,
            "is_complete": is_complete
        }
        
        if is_complete:
            self.reset_accumulator()
            
        return output_vector

    # Legacy compatibility alias
    def process_hourly_tick(self, timestamp_val, h1_open, h1_high, h1_low, h1_close, h1_atr):
        return self.process_minute_tick(timestamp_val, h1_open, h1_high, h1_low, h1_close, h1_atr)


# ---------------------------------------------------------------------------
# Split-aware data loading (Stage 2, Step 5)
# ---------------------------------------------------------------------------

BAR_COLUMNS = ["timestamp", "open", "high", "low", "close"]


def _default_instruments_path():
    """instruments.json in configs/."""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "configs", "instruments.json")


def _table_names_from_registry(instruments_path=None):
    """symbol -> DuckDB table name, from instruments.json (Section 3.11).

    The registry is the only source of truth for table names. A symbol with
    no registry entry is unknown to the loader.
    """
    path = instruments_path or _default_instruments_path()
    if not os.path.exists(path):
        raise FileNotFoundError("No instruments registry at %s" % path)
    with open(path, "r", encoding="utf-8") as f:
        registry = json.load(f)
    instruments = registry.get("instruments", registry)
    if not isinstance(instruments, dict):
        raise ValueError("instruments.json has no 'instruments' mapping in %s" % path)
    return {symbol: entry["table_name"] for symbol, entry in instruments.items()}


def _quote_identifier(name):
    """Quote a DuckDB identifier (table name) with double quotes."""
    return '"%s"' % str(name).replace('"', '""')


class SplitAwareDataLoader:
    """Split-aware loader for OHLC + timestamp bars (Stage 2).

    Serves sandbox and validation data on request, and refuses holdout data
    until data_split.py unlocks it once. After the one allowed holdout read
    it marks the holdout used (in the split manifest) and refuses again.

    The split dates come from the split manifest written by data_split.py;
    the manifest is re-read on every request, so an unlock performed after
    this loader was created is honoured. Bars come from the per-instrument
    DuckDB table named in instruments.json; the query selects only
    timestamp, open, high, low, close — no volume, no macro / COT /
    sentiment columns.

    Pass an existing DuckDB connection (``connection=``) to share one, or a
    database path (``db_path=``) to open one here. ``table_names`` overrides
    the registry (dict symbol -> table) — for tests only.
    """

    def __init__(self, manifest_path=None, db_path=None, connection=None,
                 instruments_path=None, table_names=None):
        self.manifest_path = manifest_path or data_split.default_manifest_path()
        self._manifest = data_split.read_manifest(self.manifest_path)
        if table_names is not None:
            self.table_names = dict(table_names)
        else:
            self.table_names = _table_names_from_registry(instruments_path)
        self._own_connection = False
        if connection is not None:
            self.connection = connection
        elif db_path is not None:
            import duckdb
            self.connection = duckdb.connect(db_path)
            self._own_connection = True
        else:
            raise ValueError("Pass a DuckDB connection or a db_path")

        # UTC rule: every timestamp the engine sees is UTC. DuckDB reads
        # naive timestamps in the session timezone, so pin this connection
        # to UTC - reads and query dates alike. Same approach as
        # duckdb_ingest.py already uses.
        self.connection.execute("SET TimeZone = 'UTC';")

    def close(self):
        """Close the connection, but only if this loader opened it."""
        if self._own_connection and self.connection is not None:
            self.connection.close()
            self.connection = None

    def _refresh_manifest(self):
        self._manifest = data_split.read_manifest(self.manifest_path)
        return self._manifest

    def _part_bounds(self, part):
        """(start, end) datetimes covering the whole days of a part.

        Returned as timezone-aware UTC: a manifest date means midnight
        UTC at the start of that date, explicitly, so no consumer can
        read it in another timezone.
        """
        from datetime import datetime, time, timedelta, timezone
        split = data_split.split_from_manifest(self._manifest)
        if part not in split:
            raise ValueError("Unknown part %r; expected one of %s"
                             % (part, sorted(split.keys())))
        start = datetime.combine(split[part]["start"], time.min,
                                 tzinfo=timezone.utc)
        end = datetime.combine(split[part]["end"] + timedelta(days=1),
                               time.min, tzinfo=timezone.utc)
        return start, end

    def _query_bars(self, table_name, start, end):
        sql = (
            "SELECT timestamp, open, high, low, close FROM %s "
            "WHERE timestamp >= ? AND timestamp < ? ORDER BY timestamp"
            % _quote_identifier(table_name)
        )
        df = self.connection.execute(sql, [start, end]).fetchdf()
        if df.empty:
            return pd.DataFrame(columns=BAR_COLUMNS)
        return df[BAR_COLUMNS]

    def get_bars(self, symbol, part):
        """Bars for one instrument in one part.

        ``part`` is "sandbox", "validation", or "holdout". Returns a pandas
        DataFrame with exactly the columns timestamp, open, high, low, close,
        ordered by timestamp. Raises HoldoutLockedError if the holdout is
        requested before unlock, and HoldoutUsedError if it was already read
        once. Raises ValueError for an unknown symbol or part.
        """
        if part not in data_split.PARTS:
            raise ValueError("Unknown part %r; expected one of %s"
                             % (part, list(data_split.PARTS)))
        if symbol not in self.table_names:
            raise ValueError("Unknown symbol %r; no table in instruments.json" % symbol)

        manifest = self._refresh_manifest()
        if part == "holdout":
            state = data_split.holdout_state(manifest)
            if state == data_split.HOLDOUT_LOCKED:
                raise HoldoutLockedError(
                    "Holdout is locked; unlock it once with data_split.py before reading"
                )
            if state == data_split.HOLDOUT_USED:
                raise HoldoutUsedError(
                    "Holdout was already read once; it can never be read again"
                )

        start, end = self._part_bounds(part)
        df = self._query_bars(self.table_names[symbol], start, end)

        if part == "holdout":
            # The one allowed read just happened: mark it used so the next
            # request refuses, even from a fresh loader.
            data_split.consume_holdout_read(self.manifest_path)
        return df
