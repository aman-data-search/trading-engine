"""
Module A: Core Data Flow - High-Frequency M1 Stateful Stream Resampling Engine
File Name: data_handler.py
Role: Accumulates 1-Minute Ticks into Multi-Timeframe Candles (1m, 5m, 15m, 30m, 1h, 4h, 1d)
Directives: Zero-Boilerplate, Verbatim Complete-File Rule, Look-Ahead Bias Prevention
"""
import pandas as pd
import numpy as np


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
        """
        if self.current_open is None:
            self.current_open = m1_open
            
        self.current_high = max(self.current_high, m1_high)
        self.current_low = min(self.current_low, m1_low)
        self.current_close = m1_close
        self.current_volume += m1_volume
        
        is_complete = self._check_boundary_condition(timestamp_val)
        
        output_vector = {
            "timestamp": timestamp_val,
            "open": self.current_open,
            "high": self.current_high,
            "low": self.current_low,
            "close": self.current_close,
            "volume": self.current_volume,
            "ATR": m1_atr,
            "is_complete": is_complete
        }
        
        if is_complete:
            self.reset_accumulator()
            
        return output_vector

    # Legacy compatibility alias
    def process_hourly_tick(self, timestamp_val, h1_open, h1_high, h1_low, h1_close, h1_atr):
        return self.process_minute_tick(timestamp_val, h1_open, h1_high, h1_low, h1_close, h1_atr)