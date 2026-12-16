#!/usr/bin/env python
"""
Create a cloud-optimized HDF5 file with consolidated metadata.
"""

import h5py
import numpy as np
import os


def create_consolidated_file(output_path, num_datasets=200):
    """
    Create a file with consolidated metadata using libver='latest'.
    """
    print(f"Creating consolidated file: {output_path}")
    
    # Use latest file format version for better metadata handling
    with h5py.File(output_path, 'w', libver='latest') as f:
        for i in range(num_datasets):
            # Create datasets similar to CATSHTM
            main_ds = f.create_dataset(
                f'htm_{457200+i}',
                shape=(27, 500 + i % 100),
                dtype=np.float64,
                chunks=(27, 100),
                compression=32015,  # zstd
                compression_opts=(5,) if hasattr(h5py, 'h5z') else None
            )
            
            # Add some data
            main_ds[:] = np.random.rand(*main_ds.shape)
            
            # Add index dataset
            ind_ds = f.create_dataset(
                f'htm_{457200+i}_Ind',
                shape=(2, 20),
                dtype=np.float64,
                chunks=(2, 20),
                compression=32015,
                compression_opts=(5,)
            )
            ind_ds[:] = np.random.rand(*ind_ds.shape)
    
    print(f"✅ File created")
    
    # Report metadata size
    with h5py.File(output_path, 'r') as f:
        # This is approximate - actual metadata size
        total_size = os.path.getsize(output_path)
        print(f"Total file size: {total_size / 1024 / 1024:.2f} MB")
    
    return output_path


def compare_metadata_files(original_path, consolidated_path):
    """Compare metadata overhead between files."""
    print("\n" + "=" * 70)
    print("METADATA COMPARISON")
    print("=" * 70)
    
    import subprocess
    
    for label, path in [("Original", original_path), ("Consolidated", consolidated_path)]:
        result = subprocess.run(
            ['h5stat', '-F', path],
            capture_output=True, text=True
        )
        
        print(f"\n{label}:")
        for line in result.stdout.split('\n'):
            if 'Object headers' in line or 'Chunked datasets' in line or 'Total' in line:
                print(f"  {line.strip()}")
    
    orig_size = os.path.getsize(original_path)
    cons_size = os.path.getsize(consolidated_path)
    
    print(f"\nSize comparison:")
    print(f"  Original: {orig_size / 1024 / 1024:.2f} MB")
    print(f"  Consolidated: {cons_size / 1024 / 1024:.2f} MB")
    print(f"  Difference: {(cons_size - orig_size) / 1024 / 1024:+.2f} MB")


def main():
    import hdf5plugin  # Ensure zstd is registered
    
    original = "/tmp/catshtm_inspection/GAIADR2_htm_457200_zstd.hdf5"
    consolidated = "/tmp/catshtm_inspection/GAIADR2_htm_457200_consolidated.hdf5"
    
    if not os.path.exists(original):
        print(f"Original file not found: {original}")
        return
    
    # Create consolidated version
    create_consolidated_file(consolidated, num_datasets=100)  # Half for demo
    
    # Compare
    compare_metadata_files(original, consolidated)


if __name__ == "__main__":
    main()
