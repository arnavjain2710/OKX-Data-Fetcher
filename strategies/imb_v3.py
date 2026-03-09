import sys
import os
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '../backtesters')))
from backtester_v3 import Backtester

imb_list = []
threshold = 0.2

def set_position(backtester, timestamp):
    """
    Your strategy function.
    It receives the backtester instance and the current timestamp.
    It must return 'long', 'short', or 'flat'.
    """
    # Get the required data for this timestamp from the backtester's data
    data_point = backtester.data.loc[timestamp]
    order_imb = data_point['top_500_quote_imbalance']
    mid_price = data_point['mid_price']
    best_ask = data_point['best_ask']
    best_bid = data_point['best_bid']
    
    stats = backtester.get_current_stats()
    current_pos = stats['current_position']
    last_trade_time = stats['last_trade_timestamp']
    
    if last_trade_time is not None:
        time_difference = (timestamp - last_trade_time).total_seconds()

        if time_difference < 5:
            return 'flat'
    
    if order_imb > threshold:
        return 'long'
    elif order_imb < -threshold:
        return 'short'
    else:
        return 'flat'
    # if len(imb_list) < 60:
    #     imb_list.append(order_imb)
    #     return 'flat'
    # else:
    #     imb_list.pop(0)
    #     imb_list.append(order_imb)
        


    # imb_change = imb_list[-1] - imb_list[0]
    

    
    # # print(f"Timestamp: {timestamp}, Mid Price: {mid_price}, Best Ask: {best_ask}, Best Bid: {best_bid}, Order Imbalance Change: {imb_change}")
    # if imb_change > threshold:
    #     return 'long'
    # elif imb_change < -threshold:
    #     return 'short'

DATA_DIR = '/home/shahid/3.Arnav/crypto/orderbook_data/ETH-USDT_run_0' # <-- CHANGE THIS
INITIAL_CAPITAL = 1000

# Initialize with verbose=True to get live trade logs
my_backtester = Backtester(data_directory=DATA_DIR, 
                            initial_capital=INITIAL_CAPITAL, 
                            transaction_cost_bps=0.5,
                            verbose=True) # <-- Set to True for live logging

my_backtester.run(strategy_function=set_position)
my_backtester.get_pnl()
