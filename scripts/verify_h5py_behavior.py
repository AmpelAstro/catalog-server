#!/usr/bin/env python
"""
Test if h5py.File secretly reads data during open().
"""

import os
import time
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


def test_open_vs_read():
    """Compare time to open file vs read dataset."""
    file_path = f"{s3_base}GAIA/DR2/GAIADR2_htm_174700.hdf5"
    dataset_name = "htm_174761"
    
    print("Testing: Does h5py.File secretly read data?")
    print(f"File: {file_path}")
    print(f"Dataset: {dataset_name}")
    print("-" * 70)
    
    # Test 1: Just open and close (don't read)
    print("\nTest 1: Open and close WITHOUT reading dataset")
    times_open_only = []
    for i in range(5):
        t0 = time.perf_counter()
        with h5py.File(file_path, "r", driver="ros3") as f:
            # Don't access the dataset
            pass
        t1 = time.perf_counter()
        times_open_only.append(t1 - t0)
        print(f"  Iteration {i+1}: {t1-t0:.3f}s")
    
    avg_open = sum(times_open_only) / len(times_open_only)
    print(f"  Average: {avg_open:.3f}s")
    
    # Test 2: Open, read dataset, close
    print("\nTest 2: Open, READ dataset, close")
    times_open_and_read = []
    for i in range(5):
        t0 = time.perf_counter()
        with h5py.File(file_path, "r", driver="ros3") as f:
            data = np.array(f[dataset_name])
        t1 = time.perf_counter()
        times_open_and_read.append(t1 - t0)
        print(f"  Iteration {i+1}: {t1-t0:.3f}s, shape={data.shape}")
    
    avg_open_read = sum(times_open_and_read) / len(times_open_and_read)
    print(f"  Average: {avg_open_read:.3f}s")
    
    # Test 3: Open, access dataset metadata only, close
    print("\nTest 3: Open, access METADATA only (shape, dtype), close")
    times_metadata_only = []
    for i in range(5):
        t0 = time.perf_counter()
        with h5py.File(file_path, "r", driver="ros3") as f:
            ds = f[dataset_name]
            _ = ds.shape
            _ = ds.dtype
            # Don't read actual data
        t1 = time.perf_counter()
        times_metadata_only.append(t1 - t0)
        print(f"  Iteration {i+1}: {t1-t0:.3f}s")
    
    avg_metadata = sum(times_metadata_only) / len(times_metadata_only)
    print(f"  Average: {avg_metadata:.3f}s")
    
    # Analysis
    print("\n" + "=" * 70)
    print("ANALYSIS")
    print("=" * 70)
    print(f"Open only:           {avg_open:.3f}s")
    print(f"Metadata access:     {avg_metadata:.3f}s")
    print(f"Open + Read:         {avg_open_read:.3f}s")
    print(f"Estimated read time: {avg_open_read - avg_open:.3f}s")
    
    read_overhead = avg_open_read - avg_open
    if read_overhead < 0.01:
        print(f"\n✓ CONCLUSIVE: h5py.File does NOT secretly read data!")
        print(f"  Reading adds only {read_overhead*1000:.1f}ms overhead")
    else:
        print(f"\n⚠️  Possible: Reading adds {read_overhead:.3f}s")


def test_large_file():
    """Test with the large index file."""
    file_path = f"{s3_base}GAIA/DR2/GAIADR2_htm.hdf5"
    dataset_name = "GAIADR2_HTM"
    
    print("\n" + "=" * 70)
    print("Testing LARGE file (index)")
    print("=" * 70)
    print(f"File: {file_path}")
    print(f"Dataset: {dataset_name}")
    print("-" * 70)
    
    # Open only
    print("\nOpen and close WITHOUT reading:")
    times_open = []
    for i in range(3):
        t0 = time.perf_counter()
        with h5py.File(file_path, "r", driver="ros3") as f:
            pass
        t1 = time.perf_counter()
        times_open.append(t1 - t0)
        print(f"  Iteration {i+1}: {t1-t0:.3f}s")
    avg_open = sum(times_open) / len(times_open)
    
    # Open + metadata
    print("\nOpen + access metadata:")
    times_meta = []
    for i in range(3):
        t0 = time.perf_counter()
        with h5py.File(file_path, "r", driver="ros3") as f:
            ds = f[dataset_name]
            _ = ds.shape
            _ = ds.dtype
        t1 = time.perf_counter()
        times_meta.append(t1 - t0)
        print(f"  Iteration {i+1}: {t1-t0:.3f}s")
    avg_meta = sum(times_meta) / len(times_meta)
    
    # Open + read
    print("\nOpen + read full dataset:")
    times_read = []
    for i in range(3):
        t0 = time.perf_counter()
        with h5py.File(file_path, "r", driver="ros3") as f:
            data = np.array(f[dataset_name])
        t1 = time.perf_counter()
        times_read.append(t1 - t0)
        print(f"  Iteration {i+1}: {t1-t0:.3f}s")
    avg_read = sum(times_read) / len(times_read)
    
    print("\n" + "-" * 70)
    print(f"Open only:      {avg_open:.3f}s")
    print(f"Meta access:    {avg_meta:.3f}s (+{avg_meta-avg_open:.3f}s)")
    print(f"Full read:      {avg_read:.3f}s (+{avg_read-avg_open:.3f}s)")
    print(f"Actual read:    {avg_read-avg_meta:.3f}s")


if __name__ == "__main__":
    test_open_vs_read()
    test_large_file()
