#!/usr/bin/env python
"""
Inspect actual data files to understand their trixel coverage.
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


def inspect_data_file(file_num):
    """Inspect a single data file."""
    file_path = f"{s3_base}GAIA/DR2/GAIADR2_htm_{file_num}.hdf5"
    
    print(f"\n{'='*70}")
    print(f"Inspecting: {file_path}")
    print('='*70)
    
    try:
        with h5py.File(file_path, "r", driver="ros3") as f:
            print(f"Keys: {list(f.keys())}")
            
            for key in f.keys():
                obj = f[key]
                if isinstance(obj, h5py.Dataset):
                    data = np.array(obj)
                    print(f"\nDataset '{key}':")
                    print(f"  Shape: {data.shape}")
                    print(f"  Dtype: {data.dtype}")
                    print(f"  Size: {data.nbytes / 1024:.1f} KB")
                    
                    # If it's a table, show column info
                    if len(data.shape) == 2:
                        print(f"  Columns: {data.shape[0]}, Rows: {data.shape[1]}")
                        # Check if first row might be trixel IDs
                        if data.shape[1] > 0:
                            first_vals = data[:, 0] if data.shape[0] < 10 else data[0, :5]
                            print(f"  First values: {first_vals}")
                    elif len(data.shape) == 1:
                        print(f"  First 10 values: {data[:10]}")
                elif isinstance(obj, h5py.Group):
                    print(f"\nGroup '{key}':")
                    for subkey in obj.keys():
                        print(f"  Sub-key: {subkey}")
                        subobj = obj[subkey]
                        if isinstance(subobj, h5py.Dataset):
                            data = np.array(subobj)
                            print(f"    Shape: {data.shape}, Dtype: {data.dtype}")
            
            return True
    except Exception as e:
        print(f"Error: {e}")
        return False


def main():
    # Try the files we know exist from earlier queries
    test_files = [174700, 387700, 436900, 666200]
    
    for file_num in test_files:
        success = inspect_data_file(file_num)
        if not success:
            print(f"Failed to inspect file {file_num}")
        # Limit to first 2 to save time
        if file_num == 387700:
            break


if __name__ == "__main__":
    main()
