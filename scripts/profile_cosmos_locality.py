#!/usr/bin/env python
"""
Profile Cosmos catalog to check file access locality.
Cosmos field: RA=10:00:30.12, Dec=2:12:38.80, FOV=59x59 arcmin
"""

import os
import sys
import time
from pathlib import Path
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

sys.path.insert(0, str(Path(__file__).parent))

# Track all file opens
opened_files = set()
original_h5py_file = None

def tracked_h5py_file(name, mode='r', **kwargs):
    """Wrapper for h5py.File that tracks openings."""
    global opened_files
    
    if isinstance(name, str) and 's3://' in name.lower():
        normalized = name.replace('//', '/')  # Fix double slashes
        opened_files.add(normalized)
    
    return original_h5py_file(name, mode=mode, **kwargs)


def install_tracker():
    """Install the tracking wrapper."""
    global original_h5py_file
    import h5py
    original_h5py_file = h5py.File
    h5py.File = tracked_h5py_file
    return original_h5py_file


def restore_h5py():
    """Restore original h5py.File."""
    import h5py
    h5py.File = original_h5py_file


def generate_cosmos_samples(num_points, seed=42, fov_arcmin=59.0):
    """Generate random points within the Cosmos field."""
    rng = np.random.default_rng(seed)
    
    # Cosmos center: RA=10:00:30.12 = 150.1255°, Dec=2:12:38.80" = 2.2107777°
    center_ra = 150.1255
    center_dec = 2.2107777
    
    # Field of view in degrees
    fov_ra = fov_arcmin / 60.0
    fov_dec = fov_arcmin / 60.0
    
    # Generate uniform offsets within FOV
    ra_offsets = rng.uniform(-fov_ra/2, fov_ra/2, size=num_points)
    dec_offsets = rng.uniform(-fov_dec/2, fov_dec/2, size=num_points)
    
    # Apply offsets to center
    ras = center_ra + ra_offsets
    decs = center_dec + dec_offsets
    
    return ras, decs


def run_profile(num_points=100, radius=1.5, seed=42):
    """Run the profiling with file tracking."""
    global opened_files
    opened_files = set()
    
    print("=" * 70)
    print("COSMOS FIELD LOCALITY TEST")
    print("=" * 70)
    print(f"Center: RA=150.1255°, Dec=2.21078° (10:00:30.12, +2:12:38.80)")
    print(f"FOV: 59×59 arcmin = {59/60:.2f}×{59/60:.2f} deg")
    print(f"Queries: {num_points}, Radius: {radius} arcsec, Seed: {seed}")
    print("-" * 70)
    
    # Install tracker BEFORE importing catsHTM modules
    original = install_tracker()
    
    try:
        from app.catsHTM.script import cone_search
        
        ras, decs = generate_cosmos_samples(num_points, seed)
        
        print(f"RA range: [{ras.min():.4f}, {ras.max():.4f}] deg")
        print(f"Dec range: [{decs.min():.4f}, {decs.max():.4f}] deg")
        print(f"Delta RA: {ras.max() - ras.min():.4f} deg")
        print(f"Delta Dec: {decs.max() - decs.min():.4f} deg")
        print(f"\nRunning {num_points} queries...")
        
        times = []
        for i in range(num_points):
            ra = ras[i]
            dec = decs[i]
            
            start_time = time.time()
            try:
                CatDir = os.environ.get('CATSHTM_DIR', 
                                       f"s3://{os.environ['CATSHTM_S3_BUCKET']}/catsHTM2/")
                result = cone_search('Cosmos', ra, dec, radius, 
                                     catalogs_dir=CatDir, verbose=0)
                elapsed = time.time() - start_time
                times.append(elapsed)
                
                if i % 20 == 0 or i < 3:
                    print(f"  Query {i+1:3d}: {elapsed*1000:7.1f}ms, rows={len(result)}")
            except Exception as e:
                elapsed = time.time() - start_time
                times.append(elapsed)
                print(f"  Query {i+1:3d}: ERROR - {str(e)[:60]}")
        
        print("\n" + "-" * 70)
        print("RESULTS")
        print("-" * 70)
        print(f"Total queries: {num_points}")
        print(f"Unique S3 files opened: {len(opened_files)}")
        
        if times:
            print(f"Average time: {np.mean(times)*1000:.1f}ms")
            print(f"Min time: {np.min(times)*1000:.1f}ms")
            print(f"Max time: {np.max(times)*1000:.1f}ms")
            print(f"Std dev: {np.std(times)*1000:.1f}ms")
        
        if opened_files:
            print(f"\nFiles opened:")
            cosmos_files = [f for f in sorted(opened_files) if 'Cosmos' in f or 'cosmos' in f]
            index_files = [f for f in sorted(opened_files) if 'Cosmos' not in f and 'cosmos' not in f]
            
            if cosmos_files:
                for idx, f in enumerate(cosmos_files):
                    print(f"  {idx+1}. {f}")
                if len(cosmos_files) > 20:
                    print(f"  ... and {len(cosmos_files) - 20} more")
            
            if index_files:
                print(f"\nIndex files:")
                for f in index_files:
                    print(f"  {f}")
            
            print(f"\nFile reuse analysis:")
            print(f"  Total unique files: {len(opened_files)}")
            print(f"  Queries per file (avg): {num_points / len(cosmos_files):.2f}")
            
            if len(cosmos_files) < num_points:
                print(f"  ✅ EXCELLENT: Only {len(cosmos_files)} files serve {num_points} queries!")
                print(f"  Amortized overhead: {np.mean(times)*1000/num_points:.1f}ms per query")
            elif len(cosmos_files) == num_points:
                print(f"  ⚠️  Each query hits a different file (no reuse)")
            else:
                print(f"  ❌ More files than queries (shouldn't happen)")
        else:
            print("\nWARNING: No S3 files were detected!")
        
        return len(opened_files)
        
    finally:
        restore_h5py()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("-n", type=int, default=100, help="Number of queries")
    parser.add_argument("--radius", type=float, default=1.5, help="Search radius in arcsec")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    args = parser.parse_args()
    
    run_profile(
        num_points=args.n,
        radius=args.radius,
        seed=args.seed
    )
