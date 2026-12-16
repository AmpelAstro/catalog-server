#!/usr/bin/env python
"""
Repack CATSHTM2 HDF5 files to be cloud-optimized.
Uses chunking + compression (zstd preferred, gzip as fallback).
"""


import os
import sys
from pathlib import Path
import h5py
import numpy as np

# Import hdf5plugin to register zstd and other filters
try:
    import hdf5plugin
    ZSTD_AVAILABLE = True
except ImportError:
    ZSTD_AVAILABLE = False
    print("Warning: hdf5plugin not available, falling back to gzip")


def repack_file(input_path, output_path, chunk_shape=(100, 100), compression='zstd', comp_level=5):
    """
    Repack an HDF5 file with chunking and compression.
    
    Args:
        input_path: Input HDF5 file path
        output_path: Output HDF5 file path
        chunk_shape: Tuple specifying chunk dimensions
        compression: Compression type ('zstd', 'gzip', 'lzf', 'szip', or None)
        comp_level: Compression level (0-9)
    """
    # Handle zstd specially - it uses filter ID 32015
    use_zstd_filter = compression == 'zstd' and ZSTD_AVAILABLE
    
    # Fall back to gzip if zstd not available
    if compression == 'zstd' and not ZSTD_AVAILABLE:
        compression = 'gzip'
        print(f"Note: Using gzip instead of zstd (not available)")
    print(f"Repacking {input_path} -> {output_path}")
    print(f"  Chunk shape: {chunk_shape}")
    print(f"  Compression: {compression} (level {comp_level})")
    
    with h5py.File(input_path, 'r') as fin:
        with h5py.File(output_path, 'w') as fout:
            
            # Copy all datasets with new storage properties
            for key in fin.keys():
                # Skip _Ind datasets as they are unused
                if key.endswith('_Ind'):
                    print(f"  Skipping unused dataset: {key}")
                    continue
                    
                obj = fin[key]
                
                if isinstance(obj, h5py.Dataset):
                    # Determine optimal chunk shape based on dataset shape
                    ds_shape = obj.shape
                    
                    # For 2D datasets, use sensible chunks
                    if len(ds_shape) == 2:
                        # Aim for ~100KB chunks
                        target_rows = min(chunk_shape[0], ds_shape[0])
                        target_cols = min(chunk_shape[1], ds_shape[1])
                        
                        # Adjust to fit within reasonable size
                        chunk_size_bytes = target_rows * target_cols * obj.dtype.itemsize
                        if chunk_size_bytes > 1_000_000:  # Too big
                            scale_factor = int(np.ceil(chunk_size_bytes / 1_000_000))
                            target_rows = max(1, target_rows // scale_factor)
                            target_cols = max(1, target_cols // scale_factor)
                        
                        actual_chunk = (target_rows, target_cols)
                    elif len(ds_shape) == 1:
                        actual_chunk = (min(chunk_shape[0], ds_shape[0]),)
                    else:
                        actual_chunk = chunk_shape[:len(ds_shape)]
                    
                    # Build compression options
                    comp_kwargs = {}
                    
                    if use_zstd_filter:
                        # Use zstd via filter ID 32015
                        dcpl = h5py.h5p.create(h5py.h5p.DATASET_CREATE)
                        dcpl.set_chunk(actual_chunk)
                        dcpl.set_filter(32015, 0, (comp_level,))
                        comp_kwargs['dcpl'] = dcpl
                        print(f"  Processing {key}: shape={ds_shape}, chunk={actual_chunk}, zstd level {comp_level}")
                    elif compression:
                        comp_kwargs['compression'] = compression
                        comp_kwargs['compression_opts'] = comp_level
                        print(f"  Processing {key}: shape={ds_shape}, chunk={actual_chunk}, {compression} level {comp_level}")
                    else:
                        print(f"  Processing {key}: shape={ds_shape}, chunk={actual_chunk}")
                    
                    # Create dataset with chunking and compression
                    dset_out = fout.create_dataset(
                        key,
                        shape=ds_shape,
                        dtype=obj.dtype,
                        chunks=actual_chunk if not use_zstd_filter else None,  # chunks set in dcpl
                        **comp_kwargs
                    )
                    
                    # Copy data
                    dset_out[:] = obj[:]
                    
                    # Copy attributes if any
                    for attr_name, attr_value in obj.attrs.items():
                        dset_out.attrs[attr_name] = attr_value
                        
                elif isinstance(obj, h5py.Group):
                    # Recursively copy groups
                    fout.create_group(key)
                    for subkey in obj.keys():
                        repack_file(f'{input_path}/{key}/{subkey}', 
                                   f'{output_path}/{key}/{subkey}',
                                   chunk_shape, compression, comp_level)
    
    print(f"✅ Repacked file saved to {output_path}")
    
    # Compare sizes
    input_size = os.path.getsize(input_path)
    output_size = os.path.getsize(output_path)
    ratio = output_size / input_size * 100
    
    print(f"\nSize comparison:")
    print(f"  Original: {input_size / 1024 / 1024:.2f} MB")
    print(f"  Optimized: {output_size / 1024 / 1024:.2f} MB")
    print(f"  Ratio: {ratio:.1f}%")
    
    return output_path


def verify_cloud_optimized(file_path):
    """Verify that a file meets cloud-optimization criteria."""
    print(f"\nVerifying cloud-optimization of {file_path}:")
    
    with h5py.File(file_path, 'r') as f:
        chunked_count = 0
        compressed_count = 0
        total_datasets = 0
        
        def check_object(name, obj):
            nonlocal chunked_count, compressed_count, total_datasets
            
            if isinstance(obj, h5py.Dataset):
                total_datasets += 1
                
                plist = obj.id.get_create_plist()
                layout = plist.get_layout()
                
                if layout == h5py.h5d.CHUNKED:
                    chunked_count += 1
                
                # Check compression
                n_filters = plist.get_nfilters()
                if n_filters > 0:
                    compressed_count += 1
                    print(f"  {name}: CHUNKED, {n_filters} filter(s)")
                else:
                    print(f"  {name}: layout={layout}, no compression")
                
                return chunked_count, compressed_count, total_datasets
            
            elif isinstance(obj, h5py.Group):
                for key in obj.keys():
                    check_object(f"{name}/{key}", obj[key])
        
        for key in f.keys():
            check_object(key, f[key])
        
        print(f"\nSummary:")
        print(f"  Total datasets: {total_datasets}")
        print(f"  Chunked: {chunked_count} ({chunked_count/total_datasets*100:.0f}%)")
        print(f"  Compressed: {compressed_count} ({compressed_count/total_datasets*100:.0f}%)")
        
        if chunked_count == total_datasets and compressed_count == total_datasets:
            print(f"  ✅ FULLY CLOUD-OPTIMIZED!")
        elif chunked_count == total_datasets:
            print(f"  ⚠️  Partially optimized (chunked but not all compressed)")
        else:
            print(f"  ❌ NOT cloud-optimized")


def main():
    input_file = "/tmp/catshtm_inspection/GAIADR2_htm_457200.hdf5"
    output_file = "/tmp/catshtm_inspection/GAIADR2_htm_457200_cloud_opt.hdf5"
    
    print("=" * 70)
    print("CLOUDPACK REPACKING TOOL")
    print("=" * 70)
    
    # First, verify the original is NOT optimized
    print("\n1. Checking original file:")
    verify_cloud_optimized(input_file)
    
    # Repack with chunking and compression
    print("\n2. Repacking...")
    repack_file(
        input_path=input_file,
        output_path=output_file,
        chunk_shape=(100, 100),
        compression='gzip',
        comp_level=5
    )
    
    # Verify the result
    print("\n3. Checking optimized file:")
    verify_cloud_optimized(output_file)
    
    print("\n" + "=" * 70)
    print("DONE!")
    print("=" * 70)


if __name__ == "__main__":
    main()
