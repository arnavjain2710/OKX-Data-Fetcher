from backtester import Backtester


FILE_PATH = "orderbook_data/ETH-USDT_20250929_165103"
price_list = []
threshold = 0.0

def set_position(backtester, timestamp):
    """
    Your strategy function.
    It receives the backtester instance and the current timestamp.
    It must return 'long', 'short', or 'flat'.
    """
    # Get the required data for this timestamp from the backtester's data
    data_point = backtester.data.loc[timestamp]
    order_imb = data_point['order_imbalance']
    mid_price = data_point['mid_price']
    best_ask = data_point['best_ask']
    best_bid = data_point['best_bid']
    
    if len(price_list) < 30:
        price_list.append(mid_price)
        return 'flat'
    else:
        price_list.pop(0)
        price_list.append(mid_price)
        


    price_change = price_list[-1] - price_list[0]
    if price_change > threshold:
        return 'long'
    elif price_change < -threshold:
        return 'short'
    
    # --- Sample Strategy Logic ---
    # Go long if order imbalance is strongly positive
    # if order_imb > 0.1:
    #     return 'long'
    # # Go short if order imbalance is strongly negative
    # elif order_imb < -0.1:
    #     return 'short'
    # # Otherwise, stay flat
    # else:
    #     return 'flat'
    # return 'long'

my_backtester = Backtester(data_directory=FILE_PATH, transaction_cost_bps=1)
my_backtester.run(strategy_function=set_position)
my_backtester.get_pnl()
