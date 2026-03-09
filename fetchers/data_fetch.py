import requests
import gzip
import csv
import os
import time
from datetime import datetime, timedelta

# --- Configuration ---
# 1. Set the directory to save the compressed CSV file.
SAVE_DIRECTORY = '/home/shahid/3.Arnav/crypto/'

# 2. Choose the operational mode.
MODE = 'continuous'  # Options: 'timed' or 'continuous'
DURATION_MINUTES = 5  # Duration in minutes, only used if MODE is 'timed'.

# 3. API and Instrument settings
INSTRUMENT_ID = 'ETH-USDT'
API_ENDPOINT = 'https://www.okx.com/api/v5/market/books-full'
# The filename now ends with .csv.gz
CSV_FILENAME = f'{INSTRUMENT_ID}_full_orderbook.csv.gz'
DEPTH_SIZE = '5000' # Maximum depth

# --- Main Logic ---

def fetch_full_orderbook(session):
    """Fetches the full order book from the OKX REST API."""
    params = {'instId': INSTRUMENT_ID, 'sz': DEPTH_SIZE}
    try:
        response = session.get(API_ENDPOINT, params=params, timeout=10)
        response.raise_for_status()
        data = response.json()
        if data.get('code') == '0' and data.get('data'):
            return data['data'][0]
        else:
            print(f"API returned an error: {data.get('msg', 'Unknown error')}")
            return None
    except requests.exceptions.RequestException as e:
        print(f"An error occurred during the API request: {e}")
        return None

def process_and_save(writer, order_book_data):
    """Processes the order book data and writes it to the CSV file."""
    if not order_book_data: return
    
    asks = order_book_data.get('asks', [])
    bids = order_book_data.get('bids', [])
    orderbook_ts = order_book_data.get('ts', '')
    record_ts = datetime.now().isoformat()

    rows = []
    for price, quantity, num_orders in asks:
        rows.append([record_ts, 'ask', price, quantity, num_orders, orderbook_ts])
    
    for price, quantity, num_orders in bids:
        rows.append([record_ts, 'bid', price, quantity, num_orders, orderbook_ts])
    
    writer.writerows(rows)
    print(f"[{record_ts}] - Saved {len(asks)} asks and {len(bids)} bids to compressed file.")

def main():
    """Main function to run the data collection."""
    if not os.path.isdir(SAVE_DIRECTORY):
        print(f"Directory '{SAVE_DIRECTORY}' does not exist. Creating it now.")
        os.makedirs(SAVE_DIRECTORY)

    csv_filepath = os.path.join(SAVE_DIRECTORY, CSV_FILENAME)
    file_exists = os.path.exists(csv_filepath)
    session = requests.Session()

    print(f"Starting data collection for {INSTRUMENT_ID}.")
    print(f"Mode: {MODE}")
    if MODE == 'timed': print(f"Duration: {DURATION_MINUTES} minutes")
    print(f"Data will be saved to: {csv_filepath}")

    stop_time = None
    if MODE == 'timed':
        stop_time = datetime.now() + timedelta(minutes=DURATION_MINUTES)
    
    try:
        # --- THIS IS THE MODIFIED SECTION ---
        # Use gzip.open to write to a compressed file in append text mode ('at').
        with gzip.open(csv_filepath, 'at', newline='') as csv_file:
            writer = csv.writer(csv_file)
            
            if not file_exists:
                writer.writerow(['timestamp', 'side', 'price', 'quantity', 'num_orders', 'orderbook_ts'])
            
            while True:
                if MODE == 'timed' and datetime.now() >= stop_time:
                    print(f"Completed {DURATION_MINUTES}-minute run. Stopping.")
                    break
                
                start_time = time.time()
                order_book = fetch_full_orderbook(session)
                if order_book:
                    process_and_save(writer, order_book)
                
                elapsed_time = time.time() - start_time
                sleep_duration = max(0, 0.21 - elapsed_time) 
                time.sleep(sleep_duration)

    except KeyboardInterrupt:
        print("\nData collection stopped manually.")
    except Exception as e:
        print(f"\nAn unexpected error occurred: {e}")
    finally:
        print("Script finished.")

if __name__ == "__main__":
    main()
    
    
    
    
    
    
    
    
    
    
    
    
#  continuous data fetcher



import requests
import gzip
import csv
import os
import time
from datetime import datetime, timedelta

# --- Configuration ---
# 1. Set the main directory to save the data.
#    A subdirectory 'orderbook_data' is recommended for organization.
BASE_SAVE_DIRECTORY = '/home/shahid/3.Arnav/crypto/orderbook_data'

# 2. Choose the operational mode.
MODE = 'continuous'  # Options: 'timed' or 'continuous'
DURATION_MINUTES = 5  # Duration in minutes, only used if MODE is 'timed'.

# 3. API and Instrument settings
INSTRUMENT_ID = 'ETH-USDT'
API_ENDPOINT = 'https://www.okx.com/api/v5/market/books-full'
DEPTH_SIZE = '5000' # Maximum depth

# --- Main Logic ---

def fetch_full_orderbook(session):
    """Fetches the full order book from the OKX REST API."""
    params = {'instId': INSTRUMENT_ID, 'sz': DEPTH_SIZE}
    try:
        response = session.get(API_ENDPOINT, params=params, timeout=10)
        response.raise_for_status()
        data = response.json()
        if data.get('code') == '0' and data.get('data'):
            return data['data'][0]
        else:
            print(f"API returned an error: {data.get('msg', 'Unknown error')}")
            return None
    except requests.exceptions.RequestException as e:
        print(f"An error occurred during the API request: {e}")
        return None

def process_and_save(order_book_data, save_dir):
    """Processes the order book data and writes it to a new compressed CSV file."""
    if not order_book_data:
        return

    record_ts_iso = datetime.now().isoformat()
    filename = f"{INSTRUMENT_ID}_{order_book_data.get('ts')}.csv.gz"
    filepath = os.path.join(save_dir, filename)

    asks = order_book_data.get('asks', [])
    bids = order_book_data.get('bids', [])
    orderbook_ts = order_book_data.get('ts', '')

    rows = []
    # --- THIS IS THE CORRECTED SECTION ---
    # Unpack only 3 values per entry, matching the API response format: [price, quantity, num_orders]
    for price, quantity, num_orders in asks:
        rows.append([record_ts_iso, 'ask', price, quantity, num_orders, orderbook_ts])
    
    for price, quantity, num_orders in bids:
        rows.append([record_ts_iso, 'bid', price, quantity, num_orders, orderbook_ts])

    try:
        with gzip.open(filepath, 'wt', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(['timestamp', 'side', 'price', 'quantity', 'num_orders', 'orderbook_ts'])
            writer.writerows(rows)
        print(f"[{record_ts_iso}] - Saved {len(asks)} asks and {len(bids)} bids to {filepath}")
    except Exception as e:
        print(f"Error writing to file {filepath}: {e}")

def main():
    """Main function to run the data collection."""
    run_timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    save_directory_for_run = os.path.join(BASE_SAVE_DIRECTORY, f"{INSTRUMENT_ID}_{run_timestamp}")
    
    if not os.path.isdir(save_directory_for_run):
        print(f"Directory '{save_directory_for_run}' does not exist. Creating it now.")
        os.makedirs(save_directory_for_run, exist_ok=True)

    session = requests.Session()

    print(f"Starting data collection for {INSTRUMENT_ID}.")
    print(f"Mode: {MODE}")
    if MODE == 'timed':
        print(f"Duration: {DURATION_MINUTES} minutes")
    print(f"Data will be saved in: {save_directory_for_run}")

    stop_time = None
    if MODE == 'timed':
        stop_time = datetime.now() + timedelta(minutes=DURATION_MINUTES)
    
    try:
        while True:
            if MODE == 'timed' and datetime.now() >= stop_time:
                print(f"Completed {DURATION_MINUTES}-minute run. Stopping.")
                break
            
            start_time = time.time()
            order_book = fetch_full_orderbook(session)
            
            if order_book:
                process_and_save(order_book, save_directory_for_run)
            
            elapsed_time = time.time() - start_time
            # OKX rate limit is 20 req/2s. A 1-second sleep is a safe interval.
            sleep_duration = max(0, 1 - elapsed_time) 
            time.sleep(sleep_duration)

    except KeyboardInterrupt:
        print("\nData collection stopped manually.")
    except Exception as e:
        print(f"\nAn unexpected error occurred: {e}")
    finally:
        print("Script finished.")

if __name__ == "__main__":
    main()

