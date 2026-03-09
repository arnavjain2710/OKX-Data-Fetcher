import pandas as pd
import os

class Backtester:
    """
    A class to backtest trading strategies on order book data with detailed logging.
    """
    def __init__(self, filepath, transaction_cost_bps=2):
        """
        Initializes the backtester.
        
        Args:
            filepath (str): Path to the .csv.gz order book data file.
            transaction_cost_bps (int): Transaction cost in basis points.
        """
        self.filepath = filepath
        self.transaction_cost_rate = transaction_cost_bps / 10000.0
        self.positions_log = []
        self.current_position = 0  # 0: flat, 1: long, -1: short
        self.entry_price = 0
        
        print("Initializing backtester and loading data...")
        self.data = self._load_and_prepare_data()
        print("Data loaded and prepared successfully.")
        
    def _load_all_data(self , data_directory):
        """Loads all .csv.gz files from a directory into a single DataFrame."""
        all_files = [os.path.join(data_directory, f) for f in os.listdir(data_directory) if f.endswith('.csv.gz')]
        
        if not all_files:
            print(f"No .csv.gz files found in '{data_directory}'.")
            return pd.DataFrame()
            
        df_list = [pd.read_csv(file, compression='gzip') for file in all_files]
        return pd.concat(df_list, ignore_index=True)

    def _load_and_prepare_data(self):
        """Loads and processes the data from the CSV file."""
        # df = pd.read_csv(self.filepath, compression='gzip', index_col='timestamp', parse_dates=True)
        df = self._load_all_data(self.filepath)
        df['price'] = pd.to_numeric(df['price'])
        df['quantity'] = pd.to_numeric(df['quantity'])
        bids = df[df['side'] == 'bid']
        asks = df[df['side'] == 'ask']
        best_bids = bids.groupby('timestamp')['price'].max()
        best_asks = asks.groupby('timestamp')['price'].min()
        mid_price = (best_bids + best_asks) / 2
        bid_volume = bids.groupby('timestamp')['quantity'].sum()
        ask_volume = asks.groupby('timestamp')['quantity'].sum()
        order_imbalance = (bid_volume - ask_volume) / (bid_volume + ask_volume)

        return pd.DataFrame({
            'best_bid': best_bids, 'best_ask': best_asks,
            'mid_price': mid_price, 'order_imbalance': order_imbalance
        }).dropna()

    def get_position(self, timestamp, decision):
        """
        Executes trades with detailed logging for each action.
        """
        best_bid = self.data.loc[timestamp, 'best_bid']
        best_ask = self.data.loc[timestamp, 'best_ask']

        # --- Decision to go LONG ---
        if decision == 'long' and self.current_position != 1:
            if self.current_position == -1: self.get_position(timestamp, 'flat') # Close short first
            
            quote = best_ask
            cost = quote * self.transaction_cost_rate
            execution_price = quote + cost
            self.entry_price = execution_price
            self.current_position = 1
            self.positions_log.append({
                'timestamp': timestamp, 'type': 'open long', 'price': execution_price,
                'pnl': 0, 'best_quote': quote, 'transaction_cost': cost
            })

        # --- Decision to go SHORT ---
        elif decision == 'short' and self.current_position != -1:
            if self.current_position == 1: self.get_position(timestamp, 'flat') # Close long first

            quote = best_bid
            cost = quote * self.transaction_cost_rate
            execution_price = quote - cost
            self.entry_price = execution_price
            self.current_position = -1
            self.positions_log.append({
                'timestamp': timestamp, 'type': 'open short', 'price': execution_price,
                'pnl': 0, 'best_quote': quote, 'transaction_cost': cost
            })
            
        # --- Decision to go FLAT (close any open position) ---
        elif decision == 'flat' and self.current_position != 0:
            if self.current_position == 1: # Close long
                quote = best_bid
                cost = quote * self.transaction_cost_rate
                execution_price = quote - cost
                pnl = execution_price - self.entry_price
                self.positions_log.append({
                    'timestamp': timestamp, 'type': 'close long', 'price': execution_price,
                    'pnl': pnl, 'best_quote': quote, 'transaction_cost': cost
                })
            elif self.current_position == -1: # Close short
                quote = best_ask
                cost = quote * self.transaction_cost_rate
                execution_price = quote + cost
                pnl = self.entry_price - execution_price
                self.positions_log.append({
                    'timestamp': timestamp, 'type': 'close short', 'price': execution_price,
                    'pnl': pnl, 'best_quote': quote, 'transaction_cost': cost
                })
            
            self.current_position = 0
            self.entry_price = 0

    def run(self, strategy_function):
        """
        Runs the backtest loop and automatically squares off any open position at the end.
        """
        print("Running backtest...")
        for timestamp in self.data.index:
            decision = strategy_function(self, timestamp)
            self.get_position(timestamp, decision)
        
        if self.current_position != 0:
            last_timestamp = self.data.index[-1]
            print(f"\nPosition not flat at end of data. Squaring off at {last_timestamp}...")
            self.get_position(last_timestamp, 'flat')
            
        print("Backtest finished.")

    def get_pnl(self):
        """Prints the detailed trade log and the final PnL."""
        print("\n--- Trade Log ---")
        total_pnl = 0
        for log in self.positions_log:
            print(
                f"{log['timestamp']} | {log['type'].upper():<12} | "
                f"Best Quote: {log['best_quote']:,.4f} | "
                f"Cost: {log['transaction_cost']:,.4f} | "
                f"Exec Price: {log['price']:,.4f} | "
                f"PnL: {log['pnl']:,.4f}"
            )
            total_pnl += log['pnl']
        
        print("\n--- Summary ---")
        print(f"Total PnL: {total_pnl:,.4f}")
        return total_pnl

# # --- This is where you write your strategy ---
# def set_position(backtester, timestamp):
#     """
#     Your strategy function.
#     It receives the backtester instance and the current timestamp.
#     It must return 'long', 'short', or 'flat'.
#     """
#     # Get the required data for this timestamp from the backtester's data
#     data_point = backtester.data.loc[timestamp]
#     order_imb = data_point['order_imbalance']
#     mid_price = data_point['mid_price']
#     best_ask = data_point['best_ask']
#     best_bid = data_point['best_bid']
    
#     # --- Sample Strategy Logic ---
#     # Go long if order imbalance is strongly positive
#     if order_imb > 0.1:
#         return 'long'
#     # Go short if order imbalance is strongly negative
#     elif order_imb < -0.1:
#         return 'short'
#     # Otherwise, stay flat
#     else:
#         return 'flat'

# # --- How to use the backtester ---
# if __name__ == '__main__':
#     # Make sure this path points to your valid, readable snapshot file
#     FILE_PATH = '/home/shahid/3.Arnav/crypto/analysis_snapshot.csv.gz'
    
#     # 1. Initialize the backtester
#     my_backtester = Backtester(filepath=FILE_PATH, transaction_cost_bps=2)
    
#     # 2. Run the backtest with your strategy function
#     my_backtester.run(strategy_function=set_position)
    
#     # 3. Get the final PnL and trade log
#     my_backtester.get_pnl()
