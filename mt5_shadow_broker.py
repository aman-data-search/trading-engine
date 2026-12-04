"""
Module B: MT5 Live Shadow Broker & Offline State Reconciliation Engine (V2.0 Core)
File Name: mt5_shadow_broker.py
Role: Asynchronous MT5 Order Execution, Bidirectional Signed State Recovery, and Friction Divergence Logging
Directives: Zero-Boilerplate, Verbatim Complete-File Rule, Complete Operational Continuity
"""
import os
import json
import time
import threading
import queue
import math
import datetime
from typing import Dict, List, Any, Optional, Tuple
import MetaTrader5 as mt5
import psycopg2
from execution_handler import BaseBroker


class MT5ShadowBroker(BaseBroker):
    """
    MT5 Live Shadow Broker Layer.
    Translates engine signed target differentials into MT5 lot architecture, submits physical orders,
    audits offline closures for long and short deals, and logs divergence to PostgreSQL.
    """
    def __init__(self, db_params: Dict[str, Any], terminal_path: str, strategy_name: str = "UnknownStrategy", 
                 magic_number: int = 1001, initial_capital: float = 100000.0, friction_bps: int = 2, leverage: float = 1.0):
        super().__init__(initial_capital, friction_bps, leverage)
        self.verbose = False
        
        print("Broker: Local MT5 Black Box Shadow Broker Online (V2.0 Universal Bidirectional).")
        self.terminal_path = terminal_path
        self.strategy_name = strategy_name
        self.magic_number = int(magic_number)
        
        login_id = os.getenv("MT5_LOGIN")
        password = os.getenv("MT5_PASSWORD")
        server = os.getenv("MT5_SERVER")
        
        init_success = False
        if login_id and password and server:
            print(f"Broker: Initializing MT5 Connection for Login: {login_id}...")
            init_success = mt5.initialize(
                path=self.terminal_path,
                login=int(login_id),
                password=password,
                server=server
            )
        else:
            print("Broker: Missing explicit account variables in .env. Falling back to default terminal profile...")
            init_success = mt5.initialize(path=self.terminal_path)
            
        if not init_success:
            raise ConnectionError(f"MT5 Initialization Failed at {self.terminal_path}: {mt5.last_error()}")

        self.db_params = db_params
        self.db_queue: queue.Queue = queue.Queue()
        
        try:
            self.conn = psycopg2.connect(**self.db_params)
            self.conn.autocommit = True
            print("Broker: PostgreSQL Divergence Ledger Connected (MT5).")
        except Exception as e:
            raise ConnectionError(f"Broker Database Failure: {e}")

        threading.Thread(target=self._db_worker, daemon=True).start()

        self.instruments_meta: Dict[str, Any] = {}
        instruments_file = 'configs/instruments.json'
        if os.path.exists(instruments_file):
            with open(instruments_file, 'r') as f:
                self.instruments_meta = json.load(f).get("instruments", {})
                
        # Tracks active MT5 position tickets per instrument
        self.live_metadata: Dict[str, Dict[str, Any]] = {ticker: {'ticket': None} for ticker in self.instruments_meta.keys()}

    def _db_worker(self):
        """Asynchronously flushes execution friction and divergence metrics to PostgreSQL."""
        while True:
            data = self.db_queue.get()
            if data is None:
                break
            date, symbol, theo_pnl, phys_pnl, friction, friction_bps = data
            try:
                with self.conn.cursor() as cursor:
                    query = """
                        INSERT INTO execution_divergence_log 
                        (execution_time, symbol, strategy_name, theoretical_pnl, physical_pnl, friction_bleed, friction_bps)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """
                    cursor.execute(query, (
                        date, symbol, self.strategy_name, float(theo_pnl), float(phys_pnl), float(friction), float(friction_bps)
                    ))
            except Exception as e:
                print(f"[{date}] CRITICAL DB WRITE FAILURE: Could not log divergence for {symbol}: {e}")
            self.db_queue.task_done()

    def reconcile_offline_state(self, target_assets: List[str], lookback_hours: int = 72) -> Dict[str, Any]:
        """
        Boot Reconciliation Engine:
        1. Inspects active MT5 positions for magic_number & target_assets across both BUY and SELL sides.
        2. Scans historical MT5 deals within lookback_hours for trades closed offline.
        3. Logs frictional divergence to PostgreSQL for offline-closed positions.
        4. Synchronizes internal broker cash & signed position states to match physical reality.
        
        Returns dict of active mapped positions: {symbol: {'units': float, 'ticket': int, 'entry_price': float}}
        """
        print(f"[RECONCILIATION] Initiating offline state sweep across last {lookback_hours} hours...")
        active_positions = {}
        
        # 1. Fetch current live open positions from MT5 terminal
        live_positions = mt5.positions_get()
        active_tickets = set()
        
        if live_positions is not None:
            for pos in live_positions:
                if pos.magic == self.magic_number and pos.symbol in target_assets:
                    symbol = pos.symbol
                    ticket = pos.ticket
                    
                    meta = self.instruments_meta.get(symbol, {}).get("metadata", {})
                    contract_size = float(meta.get("contract_size", 1.0))
                    
                    # Distinguish Long (+Units) vs Short (-Units)
                    is_buy_position = (pos.type == mt5.POSITION_TYPE_BUY)
                    volume_signed = float(pos.volume) if is_buy_position else -float(pos.volume)
                    units = volume_signed * contract_size
                    entry_price = float(pos.price_open)
                    
                    margin_req = (abs(units) * entry_price) / self.leverage
                    
                    # Synchronize internal broker positions dictionary
                    self.positions[symbol] = {
                        'units': units,
                        'sim_entry_price': entry_price,
                        'margin_reserved': margin_req
                    }
                    self.cash -= margin_req
                    
                    self.live_metadata.setdefault(symbol, {})['ticket'] = ticket
                    active_tickets.add(ticket)
                    
                    active_positions[symbol] = {
                        'units': units,
                        'ticket': ticket,
                        'entry_price': entry_price
                    }
                    side_str = "LONG" if is_buy_position else "SHORT"
                    print(f"[RECONCILIATION] Active {side_str} Position Recovered: {symbol} | Units: {units:+.4f} | Lots: {pos.volume:.2f} | Entry: ${entry_price:.5f} | Ticket: #{ticket}")

        # 2. Fetch historical deals to audit offline closures (SL/TP/Manual closes)
        now_utc = datetime.datetime.now(datetime.timezone.utc)
        from_date = now_utc - datetime.timedelta(hours=lookback_hours)
        deals = mt5.history_deals_get(from_date, now_utc)
        
        if deals is not None and len(deals) > 0:
            position_deals: Dict[int, List[Any]] = {}
            for deal in deals:
                if deal.magic == self.magic_number and deal.symbol in target_assets:
                    pos_id = deal.position_id
                    if pos_id not in position_deals:
                        position_deals[pos_id] = []
                    position_deals[pos_id].append(deal)

            for pos_id, deal_list in position_deals.items():
                if pos_id not in active_tickets:
                    in_deal = next((d for d in deal_list if d.entry == mt5.DEAL_ENTRY_IN), None)
                    out_deal = next((d for d in deal_list if d.entry == mt5.DEAL_ENTRY_OUT), None)
                    
                    if in_deal and out_deal:
                        symbol = in_deal.symbol
                        deal_time_str = datetime.datetime.fromtimestamp(out_deal.time, tz=datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
                        
                        physical_pnl = float(out_deal.profit + out_deal.commission + out_deal.swap)
                        entry_p = float(in_deal.price)
                        exit_p = float(out_deal.price)
                        
                        meta = self.instruments_meta.get(symbol, {}).get("metadata", {})
                        contract_size = float(meta.get("contract_size", 1.0))
                        absolute_units = float(out_deal.volume) * contract_size
                        
                        # Side-Aware Theoretical PnL:
                        # BUY Deal in -> Long Exit: (Exit - Entry) * Units
                        # SELL Deal in -> Short Cover: (Entry - Exit) * Units
                        if in_deal.type == mt5.DEAL_TYPE_BUY:
                            theoretical_pnl = (exit_p - entry_p) * absolute_units
                        else:
                            theoretical_pnl = (entry_p - exit_p) * absolute_units
                            
                        friction_bleed = theoretical_pnl - physical_pnl
                        notional_value = absolute_units * entry_p
                        friction_bps = (friction_bleed / notional_value * 10000.0) if notional_value > 0 else 0.0
                        
                        print(f"[RECONCILIATION] Offline Closed Trade Audited: {symbol} (Ticket #{pos_id}) | Closed: {deal_time_str}")
                        print(f"                Theo PnL: ${theoretical_pnl:+.2f} | Phys PnL: ${physical_pnl:+.2f} | Friction Bleed: ${friction_bleed:+.2f} ({friction_bps:.2f} BPS)")
                        
                        self.db_queue.put((deal_time_str, symbol, theoretical_pnl, physical_pnl, friction_bleed, friction_bps))
                        
                        if symbol in self.positions:
                            self.positions[symbol] = {'units': 0.0, 'sim_entry_price': 0.0, 'margin_reserved': 0.0}

        print("[RECONCILIATION] Offline state sweep and ledger synchronization complete.")
        return active_positions

    def execute_order(self, symbol: str, signal: int, price: float, target_units: float, is_liquid: bool = True, date: str = ""):
        """
        Two-Phase Bidirectional MT5 Execution:
          1. Compute intended trade differential via pure calculation.
          2. Translate delta units into MT5 Lot architecture.
          3. Quantize and clamp volume against instruments.json metadata.
          4. Submit physical order to MT5 and await fill confirmation.
          5. Atomically commit actual executed fill to internal broker ledger.
        """
        intended = self._calc_intended_trade(symbol, signal, price, target_units, is_liquid)
        if intended is None:
            if not is_liquid:
                print(f"[{date}] [{symbol}] ORDER SKIPPED: Asset is Illiquid.")
            return

        meta = self.instruments_meta.get(symbol, {}).get("metadata", {})
        volume_min = float(meta.get("volume_min", 0.01))
        volume_max = float(meta.get("volume_max", 100.0))
        volume_step = float(meta.get("volume_step", 0.01))
        contract_size = float(meta.get("contract_size", 1.0))

        delta_units = float(intended['delta_units'])
        raw_lots = abs(delta_units) / contract_size

        decimals = max(0, int(abs(round(math.log10(volume_step)))))
        safe_lots = round(round(raw_lots / volume_step) * volume_step, decimals)

        if safe_lots < volume_min:
            print(f"[{date}] [{symbol}] ORDER SKIPPED: Sized lots {safe_lots:.4f} below broker minimum {volume_min}.")
            return

        if safe_lots > volume_max:
            print(f"[{date}] [{symbol}] RISK CLAMP ACTIVE: Scaling {safe_lots:.4f} lots down to broker ceiling {volume_max}.")
            safe_lots = volume_max

        # Submit physical order to MT5
        fill_result = self._submit_and_confirm_order(intended['action'], symbol, safe_lots, date)
        if fill_result is None:
            print(f"[{date}] [{symbol}] ORDER NOT CONFIRMED. Internal ledger left unchanged.")
            return

        actual_price, actual_lots, live_ticket = fill_result
        actual_delta_units = actual_lots * contract_size if intended['action'] == 'buy' else -(actual_lots * contract_size)

        # Atomic internal commit
        commit_result = self._commit_trade(
            symbol=symbol,
            action=intended['action'],
            actual_fill_price=actual_price,
            delta_units=actual_delta_units,
            date=date
        )

        if commit_result is None:
            return

        action_name = commit_result['action']
        p_units = commit_result['position_units']
        realized_pnl = commit_result.get('realized_pnl', 0.0)

        if abs(p_units) > 1e-8:
            self.live_metadata.setdefault(symbol, {})['ticket'] = live_ticket
        else:
            self.live_metadata.setdefault(symbol, {})['ticket'] = None

        if realized_pnl != 0.0:
            active_ticket = self.live_metadata.get(symbol, {}).get('ticket')
            if active_ticket is not None:
                threading.Thread(
                    target=self._extract_black_box_friction_mt5,
                    args=(date, symbol, active_ticket, realized_pnl),
                    daemon=True
                ).start()
            print(f"[{date}] [{symbol}] CONFIRMED {action_name:<14} | Fill: ${actual_price:.5f} | Lots: {actual_lots:.2f} | Realized PnL: ${realized_pnl:+.2f} | Cash: ${self.cash:,.2f}")
        else:
            margin_used = commit_result.get('margin_used', 0.0)
            print(f"[{date}] [{symbol}] CONFIRMED {action_name:<14} | Fill: ${actual_price:.5f} | Lots: {actual_lots:.2f} | Margin: ${margin_used:.2f} | Cash: ${self.cash:,.2f}")

    def _submit_and_confirm_order(self, action: str, symbol: str, safe_lots: float, date: str) -> Optional[Tuple[float, float, Optional[int]]]:
        """
        Submits physical MT5 order and returns (actual_fill_price, actual_filled_lots, ticket) upon confirmation.
        """
        order_type = mt5.ORDER_TYPE_BUY if action == 'buy' else mt5.ORDER_TYPE_SELL
        tick = mt5.symbol_info_tick(symbol)

        if tick is None:
            print(f"[{date}] MT5 CRITICAL: Failed to get tick data for {symbol}.")
            return None

        target_price = tick.ask if action == 'buy' else tick.bid

        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": float(safe_lots),
            "type": order_type,
            "price": target_price,
            "deviation": 20,
            "magic": self.magic_number,
            "comment": "V2.0 Universal Shadow Execution",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }

        active_ticket = self.live_metadata.get(symbol, {}).get('ticket')
        if active_ticket is not None:
            request['position'] = active_ticket

        try:
            result = mt5.order_send(request)
        except Exception as e:
            print(f"[{date}] CRITICAL LIVE EXECUTION FAILURE ({symbol}): {e}")
            return None

        if result is None or result.retcode != mt5.TRADE_RETCODE_DONE:
            comment = result.comment if result is not None else "no response returned from order_send"
            print(f"[{date}] MT5 REJECTION ({symbol}): {comment}")
            return None

        actual_price = float(result.price) if float(result.price) > 0.0 else float(target_price)
        actual_volume = float(result.volume) if getattr(result, 'volume', 0.0) else float(safe_lots)
        
        live_ticket = None
        time.sleep(0.1)
        positions = mt5.positions_get(symbol=symbol)
        if positions:
            for pos in positions:
                if pos.magic == self.magic_number and pos.symbol == symbol:
                    live_ticket = pos.ticket
                    break
        if live_ticket is None:
            live_ticket = result.order

        return actual_price, actual_volume, live_ticket

    def _extract_black_box_friction_mt5(self, date: str, symbol: str, position_ticket: int, theoretical_pnl: float):
        """Audits MT5 historical deals for closed positions to calculate and log friction bleed."""
        time.sleep(2.0)
        deals = mt5.history_deals_get(position=position_ticket)
        if deals is None or len(deals) == 0:
            return
            
        realized_profit = sum([deal.profit for deal in deals])
        total_commission = sum([deal.commission for deal in deals])
        total_swap = sum([deal.swap for deal in deals])
        
        net_physical_pnl = realized_profit + total_commission + total_swap
        total_frictional_bleed = theoretical_pnl - net_physical_pnl
        
        in_deal = next((d for d in deals if d.entry == mt5.DEAL_ENTRY_IN), None)
        meta = self.instruments_meta.get(symbol, {}).get("metadata", {})
        contract_size = float(meta.get("contract_size", 1.0))
        notional_value = (float(in_deal.volume) * contract_size * float(in_deal.price)) if in_deal else 0.0
        friction_bps = (total_frictional_bleed / notional_value * 10000.0) if notional_value > 0 else 0.0

        print(f"\n[{date}] MT5 AUDIT | {symbol} | Ticket: #{position_ticket}")
        print(f"Theoretical PnL: ${float(theoretical_pnl):+.2f}")
        print(f"Physical PnL:    ${float(net_physical_pnl):+.2f} (Profit: {realized_profit:.2f} | Com: {total_commission:.2f} | Swap: {total_swap:.2f})")
        print(f"FRICTION BLEED:  ${float(total_frictional_bleed):+.2f} ({friction_bps:.2f} BPS)\n")
        
        self.db_queue.put((date, symbol, theoretical_pnl, net_physical_pnl, total_frictional_bleed, friction_bps))