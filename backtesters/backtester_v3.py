import pandas as pd
import os
import numpy as np
import matplotlib.pyplot as plt
import re # Make sure to import the 're' module at the top of your file

class Backtester:
    """
    A class to backtest trading strategies on batched order book data,
    handling large datasets and providing detailed PnL analysis with optional verbose logging.
    """
    def __init__(self, data_directory, initial_capital, transaction_cost_bps=2, verbose=False):
        self.data_directory = data_directory
        self.initial_capital = initial_capital
        self.transaction_cost_rate = transaction_cost_bps / 10000.0
        self.verbose = verbose
        
        # --- State Variables ---
        self.positions_log = []       # For current batch trades
        self.full_positions_log = []  # For all trades across all batches
        self.current_position = 0     # 0: flat, 1: long, -1: short
        self.entry_mid_price = 0
        self.entry_best_quote = 0
        self.entry_realized_price = 0
        self.entry_timestamp = None
        self.entry_qty = 0

        # --- Data Handling ---
        self.data = pd.DataFrame()
        # Create the directory if it doesn't exist to avoid errors
        if not os.path.exists(data_directory):
            os.makedirs(data_directory)
        self.file_list = sorted([f for f in os.listdir(data_directory) if f.endswith('.csv.gz')])
        self.ema_span = 10
        self.tail_df = pd.DataFrame()  # For EMA continuity

        if self.verbose:
            print(f"Initialized Backtester in VERBOSE mode.")
            print(f"Initial Capital: {initial_capital:,.2f}, Transaction Cost: {transaction_cost_bps} bps")
        
        if not self.file_list:
            print(f"Warning: No '.csv.gz' files found in '{data_directory}'.")

    def _load_and_prepare_batch(self, filepath):
        """
        Loads a single data file and prepares features, including top 500 quote imbalance
        and its EMA, while handling EMA continuity.
        """
        try:
            raw_df = pd.read_csv(filepath, compression='gzip')
        except FileNotFoundError:
            print(f"Error: File not found at {filepath}")
            return pd.DataFrame()
            
        if raw_df.empty:
            return pd.DataFrame()

        # --- EMA Continuity Handling ---
        if not self.tail_df.empty:
            combined_raw_df = pd.concat([self.tail_df, raw_df], ignore_index=True)
        else:
            combined_raw_df = raw_df
        
        self.tail_df = raw_df.tail(self.ema_span * 2)

        df = combined_raw_df.copy()
        
        # --- Data Typing and Indexing ---
        df['orderbook_ts'] = pd.to_datetime(df['orderbook_ts'], unit='ms')
        df.set_index('orderbook_ts', inplace=True)
        df['price'] = pd.to_numeric(df['price'])
        df['quantity'] = pd.to_numeric(df['quantity'])

        # --- Feature Calculation ---
        bids = df[df['side'] == 'bid']
        asks = df[df['side'] == 'ask']

        # Group by timestamp for snapshot-based calculations
        grouped_bids = bids.groupby(level=0)
        grouped_asks = asks.groupby(level=0)

        # Standard features
        best_bids = grouped_bids['price'].max()
        best_asks = grouped_asks['price'].min()
        mid_price = (best_bids + best_asks) / 2

        best_bid_qty = grouped_bids.apply(lambda x: x.loc[x['price'] == x['price'].max(), 'quantity'].sum())
        best_ask_qty = grouped_asks.apply(lambda x: x.loc[x['price'] == x['price'].min(), 'quantity'].sum())
        best_quote_imbalance = (best_bid_qty - best_ask_qty) / (best_bid_qty + best_ask_qty)
        
        whole_bid_volume = grouped_bids['quantity'].sum()
        whole_ask_volume = grouped_asks['quantity'].sum()
        whole_order_imbalance = (whole_bid_volume - whole_ask_volume) / (whole_bid_volume + whole_ask_volume)

        # --- NEW: Top 500 Levels Imbalance ---
        # For each timestamp, get the 500 highest bid prices and sum their quantities
        top_500_bid_volume = grouped_bids.apply(lambda x: x.nlargest(500, 'price')['quantity'].sum())
        # For each timestamp, get the 500 lowest ask prices and sum their quantities
        top_500_ask_volume = grouped_asks.apply(lambda x: x.nsmallest(500, 'price')['quantity'].sum())
        # Calculate the imbalance for the top 500 levels
        top_500_quote_imbalance = (top_500_bid_volume - top_500_ask_volume) / (top_500_bid_volume + top_500_ask_volume)

        # --- Assemble DataFrame ---
        prepared_df = pd.DataFrame({
            'best_bid': best_bids,
            'best_ask': best_asks,
            'mid_price': mid_price,
            'best_quote_imbalance': best_quote_imbalance,
            'whole_order_imbalance': whole_order_imbalance,
            'top_500_quote_imbalance': top_500_quote_imbalance # New feature
        }).dropna()

        # --- Calculate All EMAs ---
        prepared_df['ema_best_quote_imb'] = prepared_df['best_quote_imbalance'].ewm(span=self.ema_span, adjust=False).mean()
        prepared_df['ema_whole_order_imb'] = prepared_df['whole_order_imbalance'].ewm(span=self.ema_span, adjust=False).mean()
        # New EMA feature
        prepared_df['ema_top_500_quote_imb'] = prepared_df['top_500_quote_imbalance'].ewm(span=self.ema_span, adjust=False).mean()

        # Return only the data corresponding to the current file, not the overlap
        start_date = pd.to_datetime(raw_df['orderbook_ts'].min(), unit='ms')
        return prepared_df.loc[start_date:]



    def get_position(self, timestamp, decision):
        """Processes a trading decision with live, verbose logging."""
        row = self.data.loc[timestamp]
        best_bid, best_ask, mid_price, imbalance = row['best_bid'], row['best_ask'], row['mid_price'], row['ema_top_500_quote_imb']

        if decision == 'long' and self.current_position != 1:
            if self.current_position == -1: self.get_position(timestamp, 'square')
            
            quote = best_ask
            self.entry_realized_price = quote * (1 + self.transaction_cost_rate)
            self.entry_qty = self.initial_capital / self.entry_realized_price
            self.entry_mid_price, self.entry_best_quote, self.entry_timestamp = mid_price, quote, timestamp
            self.current_position = 1
            self.positions_log.append({'timestamp': timestamp, 'type': 'open long', 'price': self.entry_realized_price, 'qty': self.entry_qty})
            if self.verbose:
                print(f"{timestamp} | OPEN LONG   | Price: {self.entry_realized_price:,.4f} | Qty: {self.entry_qty:,.4f}  | Imb: {imbalance:.4f}")

        elif decision == 'short' and self.current_position != -1:
            if self.current_position == 1: self.get_position(timestamp, 'square')

            quote = best_bid
            self.entry_realized_price = quote * (1 - self.transaction_cost_rate)
            self.entry_qty = self.initial_capital / self.entry_realized_price
            self.entry_mid_price, self.entry_best_quote, self.entry_timestamp = mid_price, quote, timestamp
            self.current_position = -1
            self.positions_log.append({'timestamp': timestamp, 'type': 'open short', 'price': self.entry_realized_price, 'qty': self.entry_qty})
            if self.verbose:
                print(f"{timestamp} | OPEN SHORT  | Price: {self.entry_realized_price:,.4f} | Qty: {self.entry_qty:,.4f} | Imb: {imbalance:.4f}")
            
        elif decision == 'square' and self.current_position != 0:
            duration = (timestamp - self.entry_timestamp).total_seconds()
            
            if self.current_position == 1:
                quote = best_bid
                execution_price = quote * (1 - self.transaction_cost_rate)
                pnl_realized = (execution_price - self.entry_realized_price) * self.entry_qty
                log_type = 'close long'
            else:
                quote = best_ask
                execution_price = quote * (1 + self.transaction_cost_rate)
                pnl_realized = (self.entry_realized_price - execution_price) * self.entry_qty
                log_type = 'close short'

            pnl_theoretical = (mid_price - self.entry_mid_price if self.current_position == 1 else self.entry_mid_price - mid_price) * self.entry_qty
            pnl_after_slippage = (quote - self.entry_best_quote if self.current_position == 1 else self.entry_best_quote - quote) * self.entry_qty

            self.positions_log.append({
                'timestamp': timestamp, 'type': log_type, 'price': execution_price, 'qty': self.entry_qty,
                'pnl_theoretical': pnl_theoretical, 'pnl_after_slippage': pnl_after_slippage,
                'pnl_realized': pnl_realized, 'duration': duration
            })

            if self.verbose:
                print(
                    f"{timestamp} | {log_type.upper():<11} | Price: {execution_price:,.4f} | "
                    f"Imb: {imbalance:.4f} | "
                    f"Theoretical: {pnl_theoretical:>8,.4f} | "
                    f"Slippage: {pnl_after_slippage:>8,.4f} | "
                    f"Realized: {pnl_realized:>8,.4f} | "
                    f"Duration: {duration:.2f}s"
                )
            
            self.current_position, self.entry_qty = 0, 0

    def _print_summary(self, trade_df, title):
        """Calculates and prints a performance summary for a given set of trades."""
        if trade_df.empty:
            print(f"  -> No closed trades to summarize for '{title}'.")
            return

        print(f"\n--- {title} ---")
        
        for pnl_type in ['pnl_theoretical', 'pnl_after_slippage', 'pnl_realized']:
            pnl_series = trade_df[pnl_type].dropna()
            if pnl_series.empty:
                continue

            total_pnl = pnl_series.sum()
            wins = int((pnl_series > 0).sum())
            losses = int((pnl_series <= 0).sum())
            win_rate = wins / (wins + losses) if (wins + losses) > 0 else 0
            
            sharpe_ratio = pnl_series.mean() / pnl_series.std() if pnl_series.std() != 0 else np.nan

            print(f"\n  Metrics for {pnl_type}:")
            print(f"    Total PnL: {total_pnl:>12,.4f}")
            print(f"    Win Rate:  {win_rate:<12.2%} ({wins} wins, {losses} losses)")
            print(f"    Sharpe Ratio (per-trade): {sharpe_ratio:<7.4f}")



    def run(self, strategy_function):
        if not self.file_list:
            print("No data files to process. Exiting run.")
            return

        # --- NEW: Custom Sorting for Filenames ---
        def get_hour_from_filename(filename):
            """Extracts the integer hour from filenames like 'data_hour_19.csv.gz'."""
            match = re.search(r'data_hour_(\d+)', filename)
            if match:
                # Return the integer value of the number found
                return int(match.group(1))
            # Return a large number for files that don't match the pattern
            # This ensures they are sorted last
            return float('inf')

        # Sort the file list using the custom key
        sorted_files = sorted(self.file_list, key=get_hour_from_filename)
        # --- End of New Sorting Logic ---

        if self.verbose: print("\n--- Starting Backtest: Live Trade Log ---")
        self.full_positions_log = []

        for i, filename in enumerate(sorted_files): # Use the newly sorted list
            filepath = os.path.join(self.data_directory, filename)
            if self.verbose: print(f"\n>>> Processing Batch {i+1}/{len(sorted_files)}: {filename}")
            
            self.positions_log = []
            
            self.data = self._load_and_prepare_batch(filepath)
            if self.data.empty:
                if self.verbose: print("  -> Batch is empty, skipping.")
                continue

            for timestamp in self.data.index:
                decision = strategy_function(self, timestamp)
                self.get_position(timestamp, decision)


            if self.current_position != 0 and i == len(sorted_files) - 1:
                last_timestamp = self.data.index[-1]
                if self.verbose:
                    print("-" * 20)
                    print(f"Position not flat at end of backtest. Squaring off at {last_timestamp}...")
                self.get_position(last_timestamp, 'square')

            if self.verbose and self.positions_log:
                batch_df = pd.DataFrame(self.positions_log)
                batch_trades = batch_df[batch_df['type'].str.contains('close')]
                self._print_summary(batch_trades, f"Batch {i+1} Summary")
                
            self.full_positions_log.extend(self.positions_log)
        
        if self.verbose: print("\n\n--- Backtest Finished ---")


    def get_pnl(self, plot_file="pnl_curves.png"):
        """
        Calculates and prints the final overall performance summary, including PnL curves
        and detailed trade duration metrics.
        """
        if not self.full_positions_log:
            print("No trades were executed across all batches.")
            return None, {}

        log_df = pd.DataFrame(self.full_positions_log)
        trade_df = log_df[log_df['type'].str.contains('close')].copy()

        if trade_df.empty:
            print("No closing trades were made in the entire backtest.")
            return 0, {}

        # --- Print Final PnL and Sharpe Summary ---
        self._print_summary(trade_df, "Final Overall Performance Summary")

        # --- NEW: Calculate and Print Trade Duration Metrics ---
        durations = trade_df['duration'].dropna()
        if not durations.empty:
            print("\n--- Overall Trade Duration Metrics ---")
            avg_dur = durations.mean()
            min_dur = durations.min()
            max_dur = durations.max()
            median_dur = durations.median()
            
            # Define the percentiles you want to calculate
            percentiles_to_calc = [0.25, 0.50, 0.75, 0.90, 0.95, 0.99]
            percentiles = durations.quantile(percentiles_to_calc)

            print(f"  Average Duration: {avg_dur:.2f}s")
            print(f"  Min / Max Duration: {min_dur:.2f}s / {max_dur:.2f}s")
            print(f"  Median (50th percentile): {median_dur:.2f}s")
            print(  "  Duration Percentiles:")
            for p, val in percentiles.items():
                print(f"    {int(p*100):>3d}th percentile: {val:.2f}s")
        else:
            print("\nNo duration data available to calculate metrics.")

        # --- Plotting PnL Curves ---
        plt.figure(figsize=(12, 7))
        final_metrics = {}
        for pnl_type in ['pnl_theoretical', 'pnl_after_slippage', 'pnl_realized']:
            pnl_series = trade_df[pnl_type].dropna()
            if pnl_series.empty: continue

            cum_pnl = pnl_series.cumsum()
            total_pnl = pnl_series.sum()
            final_metrics[pnl_type] = {'cum_pnl_series': cum_pnl, 'total_pnl': total_pnl}

            plt.plot(cum_pnl.values, label=f"{pnl_type.replace('_',' ').title()} (Total: {total_pnl:.2f})")
        
        plt.title("Overall Cumulative PnL Curves")
        plt.xlabel("Trade Number")
        plt.ylabel("Cumulative PnL")
        plt.legend()
        plt.grid(True, linestyle='--', alpha=0.6)
        plt.tight_layout()
        plt.savefig(plot_file)
        print(f"\nOverall PnL curve plot saved to {plot_file}")
        
        return final_metrics.get('pnl_realized', {}).get('total_pnl', 0), final_metrics

    
    def get_current_stats(self):
        """
        Returns a dictionary with the current position status and the timestamp of the last trade.
        
        Returns:
            dict: A dictionary containing:
                - 'current_position' (str): 'long', 'short', or 'flat'.
                - 'last_trade_timestamp' (pd.Timestamp or None): The timestamp of the last recorded trade.
        """
        # Map the internal position state (1, -1, 0) to a human-readable string
        position_map = {1: 'long', -1: 'short', 0: 'flat'}
        current_position_str = position_map.get(self.current_position, 'unknown')

        # Get the timestamp of the last trade from the log
        last_trade_timestamp = None
        if self.positions_log:
            # The last entry in the log is the most recent trade
            last_trade_timestamp = self.positions_log[-1].get('timestamp')

        return {
            'current_position': current_position_str,
            'last_trade_timestamp': last_trade_timestamp
        }


