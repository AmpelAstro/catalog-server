#!/usr/bin/env python
"""
Check HDF5 chunking and file layout for CATSHTM files.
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

def inspect_file(file_path, dataset_name=None):
    """Inspect an HDF5 file and report chunking information."""
    print(f"\n{'='*70}")
    print(f"File: {file_path}")
    print('='*70)
    
    try:
        with h5py.File(file_path, "r", driver="ros3") as f:
            print(f"\nFile structure:")
            def print_structure(name, obj):
                indent = "  " * name.count('/')
                if isinstance(obj, h5py.Dataset):
                    print(f"{indent}{name}: Dataset {obj.shape} {obj.dtype}")
                    compression = obj.compression if obj.compression else "None"
                    print(f"{indent}  Compression: {compression}")
                    
                    ds_size_bytes = np.prod(obj.shape) * obj.dtype.itemsize
                    print(f"{indent}  Dataset size: {ds_size_bytes:,} bytes ({ds_size_bytes/1024/1024:.2f} MB)")
                    
                    if obj.chunks is not None:
                        print(f"{indent}  Chunk shape: {obj.chunks}")
                        chunk_size_bytes = np.prod(obj.chunks) * obj.dtype.itemsize
                        print(f"{indent}  Chunk size: {chunk_size_bytes:,} bytes ({chunk_size_bytes/1024/1024:.2f} MB)")
                        num_chunks = np.prod(np.ceil(np.divide(obj.shape, obj.chunks)))
                        print(f"{indent}  Number of chunks: {int(num_chunks)}")
                    else:
                        print(f"{indent}  Contiguous storage (NO CHUNKING)")
                elif isinstance(obj, h5py.Group):
                    print(f"{indent}{name}: Group")
            
            f.visititems(print_structure)
            
            if dataset_name and dataset_name in f:
                ds = f[dataset_name]
                print(f"\nFocus on dataset: {dataset_name}")
                print(f"  Shape: {ds.shape}")
                print(f"  Dtype: {ds.dtype}")
                if ds.chunks:
                    print(f"  Chunk shape: {ds.chunks}")
                    print(f"  → Recommendation: {'GOOD' if np.prod(ds.chunks) <= 10*1024*1024 else 'TOO LARGE (>10MB)'}")
                else:
                    print(f"  → WARNING: No chunking!")
    except Exception as e:
        print(f"Error opening file: {e}")


def check_cloud_optimization():
    """Check if files follow cloud-native geo recommendations."""
    print("\n" + "="*70)
    print("Cloud-Native Geo Optimization Checklist")
    print("="*70)
    print("\nRecommendations from https://guide.cloudnativegeo.org/")
    print("1. Use chunking (not contiguous storage)")
    print("2. Chunk size: 1-10 MB (target ~4-8 MB)")
    print("3. Align chunks with common access patterns")
    print("4. Use compression (gzip, zstd, lz4)")
    print("5. Store metadata external to data chunks")


if __name__ == "__main__":
    # Inspect index file
    gaia_index = f"{s3_base}GAIA/DR2/GAIADR2_htm.hdf5"
    inspect_file(gaia_index)
    
    # Inspect a data file
    gaia_data = f"{s3_base}GAIA/DR2/GAIADR2_htm_174700.hdf5"
    inspect_file(gaia_data, dataset_name="htm_174700")
    
    check_cloud_optimization()
