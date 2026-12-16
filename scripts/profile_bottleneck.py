#!/usr/bin/env python
"""
Profile to determine if HDF5 file init or dataset read is the bottleneck.
"""

import os
import sys
import time
from pathlib import Path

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

# Instrumented load function
import h5py
import numpy as np

def timed_load_hdf5_dataset(file_path, dataset_name):
    """Load dataset with timing breakdown."""
    t0 = time.perf_counter()
    with h5py.File(file_path, "r", driver="ros3") as f:
        t_init = time.perf_counter() - t0
        
        if dataset_name not in f:
            raise KeyError(f"Dataset '{dataset_name}' not found")
        
        t_read_start = time.perf_counter()
        data = np.array(f[dataset_name])
        t_read = time.perf_counter() - t_read_start
        
        t_total = time.perf_counter() - t0
        
        return {
            'data': data,
            'time_init': t_init,
            'time_read': t_read,
            'time_total': t_total,
            'dataset_shape': data.shape,
            'dataset_size_mb': data.nbytes / 1024 / 1024
        }


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--index", action="store_true", help="Profile index file")
    parser.add_argument("--data", action="store_true", help="Profile data files")
    parser.add_argument("-n", type=int, default=5, help="Number of samples")
    args = parser.parse_args()
    
    print("=" * 70)
    print("BOTTLENECK PROFILING: File Init vs Dataset Read")
    print("=" * 70)
    
    if args.index:
        file_path = f"{s3_base}GAIA/DR2/GAIADR2_htm.hdf5"
        dataset_name = "GAIADR2_HTM"
        
        print(f"\nProfiling INDEX file: {file_path}")
        print(f"Dataset: {dataset_name}")
        print("-" * 70)
        
        times_init = []
        times_read = []
        
        for i in range(args.n):
            result = timed_load_hdf5_dataset(file_path, dataset_name)
            times_init.append(result['time_init'])
            times_read.append(result['time_read'])
            print(f"Sample {i+1}: init={result['time_init']:.3f}s, read={result['time_read']:.3f}s, "
                  f"total={result['time_total']:.3f}s, shape={result['dataset_shape']}, "
                  f"size={result['dataset_size_mb']:.1f}MB")
        
        print("-" * 70)
        print(f"Init: avg={sum(times_init)/len(times_init):.3f}s, min={min(times_init):.3f}s, max={max(times_init):.3f}s")
        print(f"Read: avg={sum(times_read)/len(times_read):.3f}s, min={min(times_read):.3f}s, max={max(times_read):.3f}s")
        print(f"Ratio: {(sum(times_init)/sum(times_read)):.2f}x (init/read)")
    
    if args.data:
        # Sample a few data files from the previous run
        data_files = [
            f"{s3_base}GAIA/DR2/GAIADR2_htm_174700.hdf5::htm_174761",
            f"{s3_base}GAIA/DR2/GAIADR2_htm_387700.hdf5::htm_387761",
            f"{s3_base}GAIA/DR2/GAIADR2_htm_436900.hdf5::htm_436961",
            f"{s3_base}GAIA/DR2/GAIADR2_htm_666200.hdf5::htm_666261",
        ]
        
        print(f"\nProfiling DATA files")
        print("-" * 70)
        
        all_times_init = []
        all_times_read = []
        
        for file_dataset in data_files:
            file_path, dataset_name = file_dataset.split("::")
            print(f"\nFile: {file_path}")
            print(f"Dataset: {dataset_name}")
            
            times_init = []
            times_read = []
            
            for i in range(args.n):
                result = timed_load_hdf5_dataset(file_path, dataset_name)
                times_init.append(result['time_init'])
                times_read.append(result['time_read'])
                print(f"  Sample {i+1}: init={result['time_init']:.3f}s, read={result['time_read']:.3f}s, "
                      f"total={result['time_total']:.3f}s, shape={result['dataset_shape']}, "
                      f"size={result['dataset_size_mb']:.2f}KB")
            
            all_times_init.extend(times_init)
            all_times_read.extend(times_read)
        
        print("\n" + "-" * 70)
        print(f"DATA FILES Aggregate:")
        print(f"Init: avg={sum(all_times_init)/len(all_times_init):.3f}s, min={min(all_times_init):.3f}s, max={max(all_times_init):.3f}s")
        print(f"Read: avg={sum(all_times_read)/len(all_times_read):.3f}s, min={min(all_times_read):.3f}s, max={max(all_times_read):.3f}s")
        print(f"Ratio: {(sum(all_times_init)/sum(all_times_read)):.2f}x (init/read)")
    
    if not args.index and not args.data:
        print("Specify --index or --data")


if __name__ == "__main__":
    main()
