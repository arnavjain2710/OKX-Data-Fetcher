import requests
import gzip
import csv
import os
import time
from datetime import datetime, timedelta

# --- Configuration ---
BASE_SAVE_DIRECTORY = '/home/nagendra/crypto/orderbook_data'
MODE = 'continuous'  # Options: 'timed' or 'continuous'
DURATION_MINUTES = 5 # Only used if MODE is 'timed'
INSTRUMENT_ID = 'ETH-USDT'
API_ENDPOINT = 'https://www.okx.com/api/v5/market/books-full'
DEPTH_SIZE = '5000'

# --- Helper Function for Run Naming ---

def get_next_run_index(base_dir, instrument_id):
    """Finds the next run index by checking existing directories."""
    prefix = f"{instrument_id}_run_"
    try:
        os.makedirs(base_dir, exist_ok=True)
        existing_items = os.listdir(base_dir)
    except OSError as e:
        print(f"Error accessing base directory {base_dir}: {e}")
        return 0

    existing_runs = [d for d in existing_items if d.startswith(prefix) and os.path.isdir(os.path.join(base_dir, d))]
    if not existing_runs:
        return 0

    indices = []
    for run in existing_runs:
        try:
            idx = int(run.replace(prefix, ''))
            indices.append(idx)
        except (ValueError, TypeError):
            continue
            
    if not indices:
        return 0
        
    return max(indices) + 1

# --- API and Data Processing Logic ---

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

def process_and_save_snapshot(order_book_data, save_dir):
    """Processes and saves data to a new, unique compressed CSV file."""
    if not order_book_data: return
    record_ts_iso = datetime.now().isoformat()
    filename = f"{INSTRUMENT_ID}_{order_book_data.get('ts')}.csv.gz"
    filepath = os.path.join(save_dir, filename)
    rows = []
    for price, qty, num_orders in order_book_data.get('asks', []):
        rows.append([record_ts_iso, 'ask', price, qty, num_orders, order_book_data.get('ts', '')])
    for price, qty, num_orders in order_book_data.get('bids', []):
        rows.append([record_ts_iso, 'bid', price, qty, num_orders, order_book_data.get('ts', '')])
    try:
        with gzip.open(filepath, 'wt', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(['timestamp', 'side', 'price', 'quantity', 'num_orders', 'orderbook_ts'])
            writer.writerows(rows)
        print(f"[{record_ts_iso}] - Saved to {os.path.basename(filepath)}")
    except Exception as e:
        print(f"Error writing to file {filepath}: {e}")

def append_to_hourly_archive(order_book_data, filepath):
    """Appends data to a single hourly gzipped CSV file."""
    if not order_book_data: return
    record_ts_iso = datetime.now().isoformat()
    file_exists = os.path.isfile(filepath)
    rows = []
    for price, qty, num_orders in order_book_data.get('asks', []):
        rows.append([record_ts_iso, 'ask', price, qty, num_orders, order_book_data.get('ts', '')])
    for price, qty, num_orders in order_book_data.get('bids', []):
        rows.append([record_ts_iso, 'bid', price, qty, num_orders, order_book_data.get('ts', '')])
    try:
        with gzip.open(filepath, 'at', newline='') as f:
            writer = csv.writer(f)
            if not file_exists:
                writer.writerow(['timestamp', 'side', 'price', 'quantity', 'num_orders', 'orderbook_ts'])
            writer.writerows(rows)
        print(f"[{record_ts_iso}] - Appended {len(rows)} rows to {os.path.basename(filepath)}", end='\r')
    except Exception as e:
        print(f"\nError writing to file {filepath}: {e}")

# --- Execution Modes ---

def run_timed_mode(session, save_directory_for_run):
    """Runs collection for a fixed duration, saving each snapshot individually."""
    print(f"Running in 'timed' mode for {DURATION_MINUTES} minutes.")
    stop_time = datetime.now() + timedelta(minutes=DURATION_MINUTES)
    try:
        while datetime.now() < stop_time:
            start_time = time.time()
            order_book = fetch_full_orderbook(session)
            if order_book:
                process_and_save_snapshot(order_book, save_directory_for_run)
            sleep_duration = max(0, 1 - (time.time() - start_time))
            time.sleep(sleep_duration)
        print(f"\nCompleted {DURATION_MINUTES}-minute run.")
    except KeyboardInterrupt:
        print("\nData collection stopped manually.")

def run_continuous_mode(session, save_directory_for_run):
    """Runs collection continuously, saving data into hourly files within the run folder."""
    print("Running in 'continuous' mode. Press Ctrl+C to stop.")
    script_start_time = datetime.now()
    current_hour_index = -1
    current_filepath = ""
    try:
        while True:
            elapsed_seconds = (datetime.now() - script_start_time).total_seconds()
            new_hour_index = int(elapsed_seconds // 3600)
            
            if new_hour_index > current_hour_index:
                current_hour_index = new_hour_index
                
                # New filename format: data_hour_i.csv.gz, saved directly in the run folder
                filename = f"data_hour_{current_hour_index}.csv.gz"
                current_filepath = os.path.join(save_directory_for_run, filename)
                
                print(f"\nNew hour block started. Data will be saved in: {current_filepath}")

            start_time = time.time()
            order_book = fetch_full_orderbook(session)
            
            if order_book:
                append_to_hourly_archive(order_book, current_filepath)
                
            sleep_duration = max(0, 1 - (time.time() - start_time))
            time.sleep(sleep_duration)
    except KeyboardInterrupt:
        print("\nData collection stopped manually.")

# --- Main ---

def main():
    """Main function to set up and start the data collection."""
    next_run_idx = get_next_run_index(BASE_SAVE_DIRECTORY, INSTRUMENT_ID)
    run_folder_name = f"{INSTRUMENT_ID}_run_{next_run_idx}"
    save_directory_for_run = os.path.join(BASE_SAVE_DIRECTORY, run_folder_name)
    
    os.makedirs(save_directory_for_run, exist_ok=True)
    
    session = requests.Session()

    print("-" * 50)
    print(f"Starting data collection for {INSTRUMENT_ID}")
    print(f"Run folder: {save_directory_for_run}")
    print(f"Mode: {MODE}")
    print("-" * 50)

    try:
        if MODE == 'continuous':
            run_continuous_mode(session, save_directory_for_run)
        elif MODE == 'timed':
            run_timed_mode(session, save_directory_for_run)
        else:
            print(f"Error: Unknown MODE '{MODE}'. Please choose 'timed' or 'continuous'.")
    except Exception as e:
        print(f"\nAn unexpected error occurred in main: {e}")
    finally:
        print("\nScript finished.")

if __name__ == "__main__":
    main()
