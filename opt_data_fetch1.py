import requests
import gzip
import csv
import os
import time
import re
from datetime import datetime, date
from concurrent.futures import ThreadPoolExecutor, as_completed
import logging
from threading import Lock
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from collections import deque

# --- Configuration ---
BASE_SAVE_DIRECTORY = '/home/nagendra/crypto/orderbook_data'
BASE_INSTRUMENT = 'ETH'
SPOT_INSTRUMENT_ID = f'{BASE_INSTRUMENT}-USDT'
OPTION_UNDERLYING = f'{BASE_INSTRUMENT}-USD'
NUM_OPTION_CONTRACTS_PER_TYPE = 10
DEPTH_SIZE = '400'
BASE_API_URL = 'https://www.okx.com/api/v5'
MAX_WORKERS = 20

# --- Logging Setup ---
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# --- GLOBAL RATE LIMITER ---
class GlobalRateLimiter:
    def __init__(self, max_requests, per_seconds):
        self.max_requests = max_requests
        self.per_seconds = per_seconds
        self.lock = Lock()
        self.request_timestamps = deque()

    def acquire(self):
        with self.lock:
            while True:
                now = time.monotonic()
                while self.request_timestamps and self.request_timestamps[0] <= now - self.per_seconds:
                    self.request_timestamps.popleft()
                
                if len(self.request_timestamps) < self.max_requests:
                    self.request_timestamps.append(now)
                    break
                
                sleep_for = (self.request_timestamps[0] + self.per_seconds) - now
                time.sleep(sleep_for)

global_limiter = GlobalRateLimiter(max_requests=40, per_seconds=2)

# --- Helper Functions ---
# *** ROBUST DIRECTORY SETUP ***
def setup_directories(hour_index):
    """Ensures the base and run-specific directories exist before returning the path."""
    # Ensure the base directory exists
    os.makedirs(BASE_SAVE_DIRECTORY, exist_ok=True)
    
    run_dir = os.path.join(BASE_SAVE_DIRECTORY, f"{SPOT_INSTRUMENT_ID}_run_{hour_index}")
    # Ensure the run-specific directory exists
    os.makedirs(run_dir, exist_ok=True)
    return run_dir

def get_current_hour_index():
    if 'SCRIPT_START_TIME' not in globals():
        globals()['SCRIPT_START_TIME'] = datetime.now()
    return int((datetime.now() - globals()['SCRIPT_START_TIME']).total_seconds() // 3600)

def create_session():
    session = requests.Session()
    retries = Retry(total=3, backoff_factor=0.5, status_forcelist=[429, 500, 502, 503, 504])
    adapter = HTTPAdapter(pool_connections=MAX_WORKERS, pool_maxsize=MAX_WORKERS, max_retries=retries)
    session.mount('https://', adapter)
    return session

# --- API Client & Data Fetching ---
def make_api_request(session, endpoint, params=None):
    global_limiter.acquire()
    try:
        response = session.get(f"{BASE_API_URL}{endpoint}", params=params, timeout=10)
        response.raise_for_status()
        data = response.json()
        if data.get('code') == '0':
            return data.get('data')
        else:
            logging.error(f"API Error on {endpoint}: {data.get('msg', 'Unknown error')}")
            return None
    except requests.exceptions.RequestException as e:
        logging.error(f"Request failed for {endpoint}: {e}")
        return None

def get_spot_price(session, inst_id):
    data = make_api_request(session, '/market/ticker', {'instId': inst_id})
    return float(data[0]['last']) if data and data[0] else None

def get_option_instruments(session, uly):
    return make_api_request(session, '/public/instruments', {'instType': 'OPTION', 'instFamily': uly})

def select_target_options(session, uly, spot_price):
    all_options = get_option_instruments(session, uly)
    if not all_options: return [], None

    def get_expiry_from_id(inst_id):
        match = re.search(r'-(\d{6})-', inst_id)
        if match:
            try: return datetime.strptime(match.group(1), '%y%m%d').date()
            except ValueError: return None
        return None

    today = date.today()
    future_expiries = {get_expiry_from_id(opt['instId']) for opt in all_options}
    valid_future_expiries = {d for d in future_expiries if d is not None and d >= today}

    if not valid_future_expiries: return [], None
    
    nearest_expiry_date = min(valid_future_expiries)
    nearest_expiry_str = nearest_expiry_date.strftime('%y%m%d')
    
    nearest_options = [opt for opt in all_options if get_expiry_from_id(opt['instId']) == nearest_expiry_date]
    
    calls = sorted([opt for opt in nearest_options if opt['optType'] == 'C'], key=lambda x: float(x['stk']))
    puts = sorted([opt for opt in nearest_options if opt['optType'] == 'P'], key=lambda x: float(x['stk']))

    itm_calls = [c for c in calls if float(c['stk']) < spot_price]
    otm_calls = [c for c in calls if float(c['stk']) >= spot_price]
    itm_puts = [p for p in puts if float(p['stk']) > spot_price]
    otm_puts = [p for p in puts if float(p['stk']) <= spot_price]

    selected_options = (
        itm_calls[-NUM_OPTION_CONTRACTS_PER_TYPE:] +
        otm_calls[:NUM_OPTION_CONTRACTS_PER_TYPE] +
        itm_puts[-NUM_OPTION_CONTRACTS_PER_TYPE:] +
        otm_puts[:NUM_OPTION_CONTRACTS_PER_TYPE]
    )
    return [opt['instId'] for opt in selected_options], nearest_expiry_str

def fetch_all_data(session, spot_inst_id, option_inst_ids, option_uly, latest_expiry_str):
    results = {}
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {}
        all_inst_ids = [spot_inst_id] + option_inst_ids
        
        for inst_id in all_inst_ids:
            # All calls are now globally rate-limited, so we can submit them together
            futures[executor.submit(make_api_request, session, '/market/candles', {'instId': inst_id, 'bar': '1m', 'limit': '1'})] = ('candle', inst_id)
            futures[executor.submit(make_api_request, session, '/market/books', {'instId': inst_id, 'sz': DEPTH_SIZE})] = ('book', inst_id)
            if 'SWAP' not in inst_id and 'USDT' not in inst_id: # Only get OI for options
                 futures[executor.submit(make_api_request, session, '/public/open-interest', {'instId': inst_id})] = ('oi', inst_id)

        futures[executor.submit(make_api_request, session, '/public/opt-summary', {'instFamily': option_uly, 'expTime': latest_expiry_str})] = ('summary', option_uly)

        for future in as_completed(futures):
            data_type, key = futures[future]
            try:
                result = future.result()
                if data_type not in results: results[data_type] = {}
                results[data_type][key] = result
            except Exception as e:
                logging.error(f"Future for {data_type} {key} failed: {e}")
    return results

# --- Data Processing and Saving ---
def calculate_metrics(order_book):
    if not order_book or not order_book.get('bids') or not order_book.get('asks'): return None, None
    best_bid, best_ask = float(order_book['bids'][0][0]), float(order_book['asks'][0][0])
    mid_price = (best_bid + best_ask) / 2
    bid_vol = sum(float(b[1]) for b in order_book['bids'][:100])
    ask_vol = sum(float(a[1]) for a in order_book['asks'][:100])
    return mid_price, (bid_vol - ask_vol) / (bid_vol + ask_vol) if (bid_vol + ask_vol) > 0 else 0

def append_to_gz_csv(filepath, header, data_rows):
    file_exists = os.path.isfile(filepath)
    try:
        with gzip.open(filepath, 'at', newline='') as f:
            writer = csv.writer(f)
            if not file_exists: writer.writerow(header)
            writer.writerows(data_rows)
    except Exception as e:
        logging.error(f"Write error for {filepath}: {e}")

def save_order_book_data(filepath, order_book, timestamp):
    if not order_book: return
    rows = []
    ob_ts = order_book.get('ts')
    for price, qty, _, num_orders in order_book.get('asks', []): rows.append([timestamp, 'ask', price, qty, num_orders, ob_ts])
    for price, qty, _, num_orders in order_book.get('bids', []): rows.append([timestamp, 'bid', price, qty, num_orders, ob_ts])
    append_to_gz_csv(filepath, ['timestamp', 'side', 'price', 'quantity', 'num_orders', 'orderbook_ts'], rows)

# --- Main Collection Logic ---
def run_collection_cycle(session, oi_storage):
    cycle_start_time = time.time()
    logging.info("--- Starting new collection cycle ---")

    spot_price = get_spot_price(session, SPOT_INSTRUMENT_ID)
    if not spot_price:
        logging.error("Failed to get spot price. Skipping cycle.")
        time.sleep(max(0, 60 - (time.time() - cycle_start_time)))
        return

    option_inst_ids, latest_expiry_str = select_target_options(session, OPTION_UNDERLYING, spot_price)
    if not option_inst_ids:
        logging.error("Failed to select option contracts. Skipping cycle.")
        time.sleep(max(0, 60 - (time.time() - cycle_start_time)))
        return

    all_data = fetch_all_data(session, SPOT_INSTRUMENT_ID, option_inst_ids, OPTION_UNDERLYING, latest_expiry_str)
    
    sync_timestamp = datetime.now().isoformat()
    hour_index = get_current_hour_index()
    run_dir = setup_directories(hour_index)
    
    eth_ob_file = os.path.join(run_dir, f'eth_order_book_hour_{hour_index}.csv.gz')
    eth_other_file = os.path.join(run_dir, f'eth_live_otherdata-hour_{hour_index}.csv.gz')
    opt_ob_file = os.path.join(run_dir, f'eth_opt_order_book_hour_{hour_index}.csv.gz')
    opt_other_file = os.path.join(run_dir, f'eth_opt_live_other_data_hour_{hour_index}.csv.gz')
    
    underlying_mid_price, spot_imbalance = None, None
    spot_book_data = all_data.get('book', {}).get(SPOT_INSTRUMENT_ID)
    if spot_book_data and spot_book_data[0]:
        save_order_book_data(eth_ob_file, spot_book_data[0], sync_timestamp)
        underlying_mid_price, spot_imbalance = calculate_metrics(spot_book_data[0])
        spot_candle = all_data.get('candle', {}).get(SPOT_INSTRUMENT_ID)
        vol_1m = spot_candle[0][5] if spot_candle and spot_candle[0] else '0'
        append_to_gz_csv(eth_other_file, ['timestamp', 'mid_price', 'order_book_imbalance_100', 'volume_1m'], [[sync_timestamp, underlying_mid_price, spot_imbalance, vol_1m]])

    opt_other_rows = []
    opt_summary_map = {item['instId']: item for item in all_data.get('summary', {}).get(OPTION_UNDERLYING, [])}

    for inst_id in option_inst_ids:
        opt_mid_price, opt_imbalance = None, None
        opt_ob = all_data.get('book', {}).get(inst_id)
        if opt_ob and opt_ob[0]:
            save_order_book_data(opt_ob_file, opt_ob[0], sync_timestamp)
            opt_mid_price, opt_imbalance = calculate_metrics(opt_ob[0])

        candle = all_data.get('candle', {}).get(inst_id)
        vol_1m = candle[0][5] if candle and candle[0] else '0'
        
        oi_data = all_data.get('oi', {}).get(inst_id)
        current_oi = oi_data[0]['oi'] if oi_data and oi_data[0] else '0'
        
        oi_change_1m = float(current_oi) - oi_storage.get(inst_id, 0)
        oi_storage[inst_id] = float(current_oi)
        
        summary = opt_summary_map.get(inst_id, {})
        
        opt_other_rows.append([
            sync_timestamp, inst_id, opt_mid_price, opt_imbalance, vol_1m, current_oi, oi_change_1m,
            summary.get('deltaBS'), summary.get('gammaBS'), summary.get('vegaBS'), summary.get('thetaBS'),
            underlying_mid_price
        ])
    
    opt_other_header = [
        'timestamp', 'instId', 'current_mid_price', 'order_book_imbalance_100', 'volume_1m', 
        'open_interest', 'oi_change_1m', 'delta', 'gamma', 'vega', 'theta', 'underlying_mid_price'
    ]
    append_to_gz_csv(opt_other_file, opt_other_header, opt_other_rows)
    
    cycle_duration = time.time() - cycle_start_time
    logging.info(f"--- Cycle complete in {cycle_duration:.2f} seconds. Data saved for {sync_timestamp} ---")
    time.sleep(max(0, 15 - cycle_duration))

def main():
    logging.info("Starting OKX data collection script.")
    session = create_session()
    oi_storage = {}
    
    try:
        while True:
            run_collection_cycle(session, oi_storage)
    except KeyboardInterrupt:
        logging.info("Script stopped manually.")
    except Exception as e:
        logging.critical(f"An unexpected critical error occurred: {e}", exc_info=True)
    finally:
        session.close()
        logging.info("Script finished.")

if __name__ == "__main__":
    main()
