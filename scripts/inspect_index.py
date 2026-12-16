#!/usr/bin/env python
"""
Inspect the actual structure of the GAIA DR2 index file.
"""

import os
import sys
from pathlib import Path
import h5py
import numpy as np

# Load environment variables from .env file
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

# Set up S3 environment for ROS3 VFD
os.environ["AWS_ENDPOINT_URL"] = os.environ["CATSHTM_S3_ENDPOINT"]
os.environ["AWS_ACCESS_KEY_ID"] = os.environ["CATSHTM_S3_ACCESS_KEY"]
os.environ["AWS_SECRET_ACCESS_KEY"] = os.environ["CATSHTM_S3_SECRET_KEY"]
os.environ["AWS_DEFAULT_REGION"] = os.environ["CATSHTM_S3_REGION"]
os.environ["H5ROSS3_PATH_STYLE"] = "1"
os.environ["H5ROSS3_AUTH_METHOD"] = "ENV_VAR"
os.environ["H5ROSS3_NO_VERIFY_SSL"] = "1"

s3_base = f"s3://{os.environ['CATSHTM_S3_BUCKET']}/catsHTM2/"


def inspect_index_detailed():
    """Deep dive into index structure."""
    index_path = f"{s3_base}GAIA/DR2/GAIADR2_htm.hdf5"
    
    print("Loading GAIA DR2 index...")
    with h5py.File(index_path, "r", driver="ros3") as f:
        # List all keys
        print(f"Keys in root: {list(f.keys())}")
        
        # Get the main dataset
        if "GAIADR2_HTM" in f:
            index_data = np.array(f["GAIADR2_HTM"])
            print(f"\nGAIADR2_HTM shape: {index_data.shape}")
            print(f"Data type: {index_data.dtype}")
            
            # Print first few rows
            print(f"\nFirst 5 rows of all columns:")
            for col_idx in range(min(13, index_data.shape[0])):
                row_values = index_data[col_idx, :5]
                print(f"  Column {col_idx}: {row_values}")
            
            # Check if column 0 might be file identifiers
            col0_unique = np.unique(index_data[0, :])
            print(f"\nColumn 0 unique values: {len(col0_unique)} (range: {min(col0_unique)} - {max(col0_unique)})")
            print(f"First 20 of column 0: {col0_unique[:20]}")
            
            # Look for file offsets or identifiers
            # Maybe the first column IS the file identifier
            # And each row corresponds to a trixel within that file
            
            if len(col0_unique) <= 20:
                print(f"\nColumn 0 appears to be FILE IDENTIFIERS!")
                for file_id in sorted(col0_unique):
                    mask = index_data[0, :] == file_id
                    count = np.sum(mask)
                    print(f"  File {file_id}: {count} trixels")
                
                total_files = len(col0_unique)
                total_trixels = index_data.shape[1]
                print(f"\nTotal files: {total_files}")
                print(f"Total trixels: {total_trixels}")
                print(f"Avg trixels per file: {total_trixels / total_files:.1f}")
                
                return total_files
        
        # Check for other datasets
        for key in f.keys():
            obj = f[key]
            if isinstance(obj, h5py.Dataset):
                print(f"\nDataset '{key}': shape={obj.shape}, dtype={obj.dtype}")
                data = np.array(obj)
                if data.size <= 100:
                    print(f"  Values: {data.flatten()[:100]}")


def count_actual_files():
    """Count actual HDF5 files in the GAIA/DR2 directory."""
    import subprocess
    
    print("\n" + "=" * 70)
    print("COUNTING ACTUAL FILES VIA MC")
    print("=" * 70)
    
    try:
        result = subprocess.run(
            ["mc", "find", f"ampel-dev/catsHTM2/GAIA/DR2/", "--name", "*.hdf5"],
            capture_output=True, text=True, timeout=60
        )
        
        if result.returncode == 0:
            files = [l.strip() for l in result.stdout.strip().split('\n') if l.strip()]
            
            # Separate index vs data files
            index_files = [f for f in files if '_htm.hdf5' in f and '_htm_' not in f]
            data_files = [f for f in files if '_htm_' in f and '.hdf5' in f]
            
            print(f"Total HDF5 files: {len(files)}")
            print(f"Index files: {len(index_files)}")
            print(f"Data files: {len(data_files)}")
            
            if data_files:
                print(f"\nFirst 10 data files:")
                for df in sorted(data_files)[:10]:
                    basename = os.path.basename(df)
                    print(f"  {basename}")
                
                print(f"\nLast 10 data files:")
                for df in sorted(data_files)[-10:]:
                    basename = os.path.basename(df)
                    print(f"  {basename}")
            
            return len(data_files)
        else:
            print(f"mc failed: {result.stderr}")
    except Exception as e:
        print(f"Error: {e}")
    
    return None


def main():
    total_files_from_index = inspect_index_detailed()
    actual_file_count = count_actual_files()
    
    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    
    if actual_file_count:
        print(f"Actual data files: {actual_file_count}")
    if total_files_from_index:
        print(f"Files inferred from index: {total_files_from_index}")
    
    # Calculate probability
    if actual_file_count:
        print(f"\nFor 100 queries over 9.6 sq deg:")
        print(f"  With {actual_file_count} total files")
        
        # Very rough estimate: 9.6 sq deg / 41253 * total_files
        files_in_area = int(actual_file_count * 9.6 / 41253)
        print(f"  Estimated files in area: ~{files_in_area}")
        
        # Probability of 100 queries hitting unique files
        if files_in_area >= 100:
            prob_unique = 1.0
            for i in range(100):
                prob_unique *= (files_in_area - i) / files_in_area
            print(f"  P(all unique) = {prob_unique*100:.4f}%")
        else:
            print(f"  Not enough files in area for 100 unique hits")


if __name__ == "__main__":
    main()
