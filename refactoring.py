import os
import gzip
import csv
from datetime import datetime

# --- Configuration ---
EXISTING_DATA_FOLDER = '/home/shahid/3.Arnav/crypto/orderbook_data/ETH-USDT_20250929_165103'
# Adjust batch size based on your available RAM and the average size of your files.
# A smaller batch size uses less memory.
BATCH_SIZE = 1000  # Number of snapshot files to process in each memory batch

# # --- Main Refactoring Logic ---

# def extract_snapshot_datetime(filename):
#     """Extracts the datetime object from a given snapshot filename."""
#     try:
#         base_name = os.path.basename(filename)
#         ts_str = base_name.replace('ETH-USDT_', '').replace('.csv.gz', '')
#         timestamp_ms = int(ts_str)
#         return datetime.fromtimestamp(timestamp_ms / 1000.0)
#     except (ValueError, TypeError):
#         print(f"Warning: Could not parse timestamp from filename: {filename}")
#         return None

# def write_batch_to_hourly_files(hourly_data, target_dir, header):
#     """
#     Appends data from a single batch to the correct hourly files.
#     Opens files in append mode to keep memory usage low.
#     """
#     for hour_idx, rows in hourly_data.items():
#         new_filename = f"data_hour_{hour_idx}.csv.gz"
#         new_filepath = os.path.join(target_dir, new_filename)
        
#         # Check if the file already exists to decide whether to write a header
#         file_exists = os.path.exists(new_filepath)
        
#         try:
#             # Use 'at' for append text mode with gzip
#             with gzip.open(new_filepath, 'at', newline='') as f_out:
#                 writer = csv.writer(f_out)
#                 if not file_exists:
#                     writer.writerow(header)
                
#                 # Sort rows for the current batch before writing
#                 rows.sort(key=lambda x: x[5])  # x[5] is 'orderbook_ts'
#                 writer.writerows(rows)
#         except Exception as e:
#             print(f"Error writing to file {new_filepath}: {e}")

# def refactor_data_directory_in_batches(target_dir, batch_size):
#     """
#     Scans a directory and consolidates snapshot files into hourly archives
#     using a batch-processing approach to conserve memory.
#     """
#     print(f"Scanning directory: {target_dir}")
#     try:
#         all_files = [f for f in os.listdir(target_dir) if f.endswith('.csv.gz') and not f.startswith('data_hour_')]
#     except FileNotFoundError:
#         print(f"Error: The directory '{target_dir}' was not found.")
#         return

#     if not all_files:
#         print("No snapshot files to refactor were found.")
#         return

#     print(f"Found {len(all_files)} snapshot files to process.")

#     # First, pre-calculate all timestamps to determine the absolute start time
#     file_datetimes = {filename: extract_snapshot_datetime(filename) for filename in all_files}
#     valid_files = {f: dt for f, dt in file_datetimes.items() if dt is not None}

#     if not valid_files:
#         print("Could not determine a start time. No valid timestamps found in filenames.")
#         return

#     start_time = min(valid_files.values())
#     print(f"Determined run start time as: {start_time.isoformat()}")

#     header = ['timestamp', 'side', 'price', 'quantity', 'num_orders', 'orderbook_ts']
#     sorted_files = sorted(valid_files.keys())
    
#     # Process the files in batches
#     for i in range(0, len(sorted_files), batch_size):
#         batch_filenames = sorted_files[i:i + batch_size]
#         print(f"--- Processing Batch {i//batch_size + 1}/{len(sorted_files)//batch_size + 1} ({len(batch_filenames)} files) ---")
        
#         # This dictionary will only hold data for the current batch
#         hourly_data_batch = {}

#         for filename in batch_filenames:
#             file_dt = valid_files[filename]
#             hour_index = int((file_dt - start_time).total_seconds() // 3600)
#             filepath = os.path.join(target_dir, filename)
            
#             try:
#                 with gzip.open(filepath, 'rt', newline='') as f_in:
#                     reader = csv.reader(f_in)
#                     next(reader)  # Skip header
#                     rows = list(reader)
                    
#                     if hour_index not in hourly_data_batch:
#                         hourly_data_batch[hour_index] = []
#                     hourly_data_batch[hour_index].extend(rows)
#             except Exception as e:
#                 print(f"Error reading file {filename}: {e}")
#                 continue
        
#         # Write the data for the current batch to disk and clear the dictionary
#         print("Writing batch data to hourly files...")
#         write_batch_to_hourly_files(hourly_data_batch, target_dir, header)
#         # Memory is freed here as hourly_data_batch goes out of scope

#     print("\nRefactoring complete.")
#     print("It is recommended to verify the new 'data_hour_*.csv.gz' files before deleting the old snapshot files.")

# if __name__ == "__main__":
#     refactor_data_directory_in_batches(EXISTING_DATA_FOLDER, BATCH_SIZE)



import os
import sys

# --- Configuration ---
# Set the full path to the directory you want to clean up.
# IMPORTANT: Make sure this path is correct before running the script.
TARGET_DIRECTORY = EXISTING_DATA_FOLDER

# --- Main Logic ---

def analyze_and_clean_directory(target_dir):
    """
    Analyzes a directory to identify files with and without 'run_' in their name,
    and then deletes the files that do not contain 'run_'.
    """
    print(f"--- Analyzing Directory: {target_dir} ---")

    # Verify the directory exists before proceeding
    if not os.path.isdir(target_dir):
        print(f"Error: Directory not found at '{target_dir}'. Please check the path.")
        return

    try:
        # Get all items (files and directories) in the target directory
        all_items = os.listdir(target_dir)
    except OSError as e:
        print(f"Error reading directory: {e}")
        return

    # --- Analysis Phase ---
    # Identify files to keep (containing 'run_') and files to delete.
    # This only considers files, not subdirectories.
    files_to_keep = []
    files_to_delete = []

    for item_name in all_items:
        full_path = os.path.join(target_dir, item_name)
        # Process only if the item is a file
        if os.path.isfile(full_path):
            if 'data_hour_' in item_name:
                files_to_keep.append(item_name)
            else:
                files_to_delete.append(item_name)

    # --- Reporting Phase ---
    print(f"Total files found: {len(files_to_keep) + len(files_to_delete)}")
    print(f"Files containing 'data_hour_' (to keep): {len(files_to_keep)}")
    print(f"Files WITHOUT 'data_hour_' (to be deleted): {len(files_to_delete)}")
    
    if not files_to_delete:
        print("\nNo files to delete. The directory is already clean.")
        return

    # --- Confirmation and Deletion Phase ---
    # Ask for user confirmation before deleting files
    print("\nFiles to be deleted:")
    for f in files_to_delete:
        print(f"  - {f}")
    
    # Using lower() to make the input case-insensitive
    proceed = input("\nAre you sure you want to permanently delete these files? (yes/no): ").lower()

    if proceed == 'yes':
        print("\n--- Starting Deletion Process ---")
        deleted_count = 0
        for filename in files_to_delete:
            file_path_to_delete = os.path.join(target_dir, filename)
            try:
                os.remove(file_path_to_delete)
                print(f"Deleted: {filename}")
                deleted_count += 1
            except OSError as e:
                print(f"Error deleting {filename}: {e}")
        print(f"\nDeletion complete. {deleted_count} file(s) removed.")
    else:
        print("\nDeletion cancelled by user.")

if __name__ == "__main__":
    analyze_and_clean_directory(TARGET_DIRECTORY)
