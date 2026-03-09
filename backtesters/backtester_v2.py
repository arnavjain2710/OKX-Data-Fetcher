import pandas as pd
import os
import numpy as np
import matplotlib.pyplot as plt

class Backtester:
    """
    A class to backtest trading strategies on order book data with detailed logging 
    for theoretical, slippage, and realized PnL.
    """
    def __init__(self, data_directory, transaction_cost_bps=2):
        self.data_directory = data_directory
        self.transaction_cost_rate = transaction_cost_bps / 10000.0
        self.positions_log = []
        self.current_position = 0  # 0: flat, 1: long, -1: short
        self.entry_mid_price = 0
        self.entry_best_quote = 0
        self.entry_realized_price = 0
        self.entry_timestamp = None  # for trade duration tracking

        print("Initializing backtester and loading data...")
        self.data = self._load_and_prepare_data()
        print("Data loaded and prepared successfully.")

    def _load_all_data(self, directory):
        all_files = [os.path.join(directory, f) for f in os.listdir(directory) if f.endswith('.csv.gz')]
        if not all_files:
            print(f"No .csv.gz files found in '{directory}'.")
            return pd.DataFrame()
        df_list = [pd.read_csv(file, compression='gzip') for file in sorted(all_files)]
        return pd.concat(df_list, ignore_index=True)

    def _load_and_prepare_data(self):
        df = self._load_all_data(self.data_directory)
        if df.empty:
            return df

        df['orderbook_ts'] = pd.to_datetime(df['orderbook_ts'], unit='ms')
        df.set_index('orderbook_ts', inplace=True)

        df['price'] = pd.to_numeric(df['price'])
        df['quantity'] = pd.to_numeric(df['quantity'])

        bids = df[df['side'] == 'bid']
        asks = df[df['side'] == 'ask']

        # ========== Best Bid/Ask prices ==========
        best_bids = bids.groupby(bids.index)['price'].max()
        best_asks = asks.groupby(asks.index)['price'].min()
        mid_price = (best_bids + best_asks) / 2

        # ========== Best Quote Quantities ==========
        best_bid_qty = bids.groupby(['orderbook_ts']).apply(
            lambda x: x.loc[x['price'] == x['price'].max(), 'quantity'].sum()
        )
        best_ask_qty = asks.groupby(['orderbook_ts']).apply(
            lambda x: x.loc[x['price'] == x['price'].min(), 'quantity'].sum()
        )

        best_quote_imbalance = (best_bid_qty - best_ask_qty) / (best_bid_qty + best_ask_qty)

        # ========== Whole Order Book Imbalance ==========
        bid_volume = bids.groupby(bids.index)['quantity'].sum()
        ask_volume = asks.groupby(asks.index)['quantity'].sum()
        order_imbalance = (bid_volume - ask_volume) / (bid_volume + ask_volume)

        prepared_df = pd.DataFrame({
            'best_bid': best_bids,
            'best_ask': best_asks,
            'mid_price': mid_price,
            'best_quote_imbalance': best_quote_imbalance,
            'whole_order_imbalance': order_imbalance
        }).dropna()

        # ========== EMA Smoothed Versions ==========
        prepared_df['ema_best_quote_imb'] = prepared_df['best_quote_imbalance'].ewm(span=10, adjust=False).mean()
        prepared_df['ema_whole_order_imb'] = prepared_df['whole_order_imbalance'].ewm(span=10, adjust=False).mean()

        return prepared_df.sort_index()


    def get_position(self, timestamp, decision):
        row = self.data.loc[timestamp]
        best_bid, best_ask, mid_price = row['best_bid'], row['best_ask'], row['mid_price']

        if decision == 'long' and self.current_position != 1:
            if self.current_position == -1: self.get_position(timestamp, 'flat')
            quote = best_ask
            cost = quote * self.transaction_cost_rate
            self.entry_realized_price = quote + cost
            self.entry_mid_price = mid_price
            self.entry_best_quote = quote
            self.entry_timestamp = timestamp
            self.current_position = 1
            self.positions_log.append({'timestamp': timestamp, 'type': 'open long', 'price': self.entry_realized_price})

        elif decision == 'short' and self.current_position != -1:
            if self.current_position == 1: self.get_position(timestamp, 'flat')
            quote = best_bid
            cost = quote * self.transaction_cost_rate
            self.entry_realized_price = quote - cost
            self.entry_mid_price = mid_price
            self.entry_best_quote = quote
            self.entry_timestamp = timestamp
            self.current_position = -1
            self.positions_log.append({'timestamp': timestamp, 'type': 'open short', 'price': self.entry_realized_price})
            
        elif decision == 'flat' and self.current_position != 0:
            pnl_theoretical, pnl_after_slippage, pnl_realized = 0, 0, 0
            duration = (timestamp - self.entry_timestamp).total_seconds() if self.entry_timestamp else None

            if self.current_position == 1:
                quote = best_bid
                cost = quote * self.transaction_cost_rate
                execution_price = quote - cost
                pnl_theoretical = mid_price - self.entry_mid_price
                pnl_after_slippage = quote - self.entry_best_quote
                pnl_realized = execution_price - self.entry_realized_price
                log_type = 'close long'
            elif self.current_position == -1:
                quote = best_ask
                cost = quote * self.transaction_cost_rate
                execution_price = quote + cost
                pnl_theoretical = self.entry_mid_price - mid_price
                pnl_after_slippage = self.entry_best_quote - quote
                pnl_realized = self.entry_realized_price - execution_price
                log_type = 'close short'

            self.positions_log.append({
                'timestamp': timestamp, 'type': log_type, 'price': execution_price,
                'pnl_theoretical': pnl_theoretical,
                'pnl_after_slippage': pnl_after_slippage,
                'pnl_realized': pnl_realized,
                'duration': duration
            })
            self.current_position = 0
            self.entry_mid_price, self.entry_best_quote, self.entry_realized_price, self.entry_timestamp = 0, 0, 0, None

    def run(self, strategy_function):
        print("Running backtest...")
        if self.data.empty:
            print("No data to backtest. Exiting.")
            return

        for timestamp in self.data.index:
            decision = strategy_function(self, timestamp)
            self.get_position(timestamp, decision)
        
        if self.current_position != 0:
            last_timestamp = self.data.index[-1]
            print(f"\nPosition not flat at end of data. Squaring off at {last_timestamp}...")
            self.get_position(last_timestamp, 'flat')
            
        print("Backtest finished.")

    def get_pnl(self, plot_file="pnl_curves.png"):
        print("\n--- Trade Log ---")
        total_pnl = {'theoretical': 0, 'after_slippage': 0, 'realized': 0}
        
        log_df = pd.DataFrame(self.positions_log).set_index('timestamp')
        trade_df = log_df[log_df['type'].str.contains('close')]  # only closed trades

        for timestamp, log in log_df.iterrows():
            if 'open' in log['type']:
                print(f"{timestamp} | {log['type'].upper():<12} | Exec Price: {log['price']:,.4f}")
            else:
                total_pnl['theoretical'] += log['pnl_theoretical']
                total_pnl['after_slippage'] += log['pnl_after_slippage']
                total_pnl['realized'] += log['pnl_realized']
                print(
                    f"{timestamp} | {log['type'].upper():<12} | Exec Price: {log['price']:,.4f} | "
                    f"Theoretical: {log['pnl_theoretical']:>8,.4f} | "
                    f"Slippage: {log['pnl_after_slippage']:>8,.4f} | "
                    f"Realized: {log['pnl_realized']:>8,.4f} | "
                    f"Duration: {log['duration']}s"
                )
        
        print("\n--- PnL Summary ---")
        print(f"Total Theoretical PnL:    {total_pnl['theoretical']:>10,.4f}")
        print(f"Total PnL after Slippage: {total_pnl['after_slippage']:>10,.4f}")
        print(f"Total Realized PnL:       {total_pnl['realized']:>10,.4f}")

        # ========== Extra Metrics ==========
        metrics = {}
        for pnl_type in ['pnl_theoretical', 'pnl_after_slippage', 'pnl_realized']:
            pnl_series = trade_df[pnl_type].dropna()

            # Win/loss count
            wins = (pnl_series > 0).sum()
            losses = (pnl_series <= 0).sum()

            # Sharpe ratio (using trades as time periods)
            sharpe = (pnl_series.mean() / pnl_series.std()) * np.sqrt(len(pnl_series)) if pnl_series.std() != 0 else np.nan

            # Cumulative PnL and max drawdown
            cum_pnl = pnl_series.cumsum()
            rolling_max = cum_pnl.cummax()
            drawdown = rolling_max - cum_pnl
            max_dd = drawdown.max()

            # Trade duration stats
            durations = trade_df['duration'].dropna()
            avg_dur = durations.mean()
            min_dur = durations.min()
            max_dur = durations.max()
            median_dur = durations.median()
            percentiles = durations.quantile([0.25, 0.5, 0.75, 0.9, 0.95])

            metrics[pnl_type] = {
                'wins': int(wins),
                'losses': int(losses),
                'sharpe': sharpe,
                'max_drawdown': max_dd,
                'cum_pnl': cum_pnl,
                'duration': {
                    'avg': avg_dur, 'min': min_dur, 'max': max_dur, 'median': median_dur,
                    'percentiles': percentiles.to_dict()
                }
            }

            print(f"\nMetrics for {pnl_type}:")
            print(f"  Profitable trades: {wins}, Losing trades: {losses}")
            print(f"  Sharpe ratio: {sharpe:.4f}")
            print(f"  Max Drawdown: {max_dd:.4f}")
            print(f"  Avg Duration: {avg_dur:.2f}s, Min: {min_dur:.2f}s, Max: {max_dur:.2f}s, Median: {median_dur:.2f}s")
            print(f"  Duration percentiles: {percentiles.to_dict()}")

        # Plot cumulative pnl curves
        plt.figure(figsize=(10, 6))
        for pnl_type, stats in metrics.items():
            plt.plot(stats['cum_pnl'], label=pnl_type)
        plt.title("Cumulative PnL Over Time")
        plt.xlabel("Trades")
        plt.ylabel("PnL")
        plt.legend()
        plt.grid(True)
        plt.tight_layout()
        plt.savefig(plot_file)
        print(f"\nPnL curves saved to {plot_file}")

        return total_pnl['realized'], metrics


# # --- This is where you write your strategy ---
# def simple_imbalance_strategy(backtester, timestamp):
#     """A simple strategy based on order book imbalance."""
#     data_point = backtester.data.loc[timestamp]
#     order_imb = data_point['order_imbalance']
    
#     # --- Strategy Logic ---
#     if order_imb > 0.05:  # Threshold for going long
#         return 'long'
#     elif order_imb < -0.05: # Threshold for going short
#         return 'short'
#     else:
#         # If imbalance is neutral, close the position
#         return 'flat'

# # --- How to use the backtester ---
# if __name__ == '__main__':
#     # Point this to the directory holding your data runs
#     DATA_DIR = '/home/shahid/3.Arnav/crypto/orderbook_data/ETH-USDT_20250929_171500' # Example path
    
#     # 1. Initialize the backtester
#     my_backtester = Backtester(data_directory=DATA_DIR, transaction_cost_bps=2)
    
#     # 2. Run the backtest with your strategy
#     my_backtester.run(strategy_function=simple_imbalance_strategy)
    
#     # 3. Get the final PnL and trade log
#     my_backtester.get_pnl()
