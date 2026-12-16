#!/usr/bin/env python
"""
Track actual h5py.File calls to count distinct file opens.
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
    
    # Record the file being opened
    if isinstance(name, str) and 's3://' in name.lower():
        # Normalize the path
        normalized = name
        if normalized.endswith('/'):
            normalized = normalized[:-1]
        opened_files.add(normalized)
        print(f"  OPENING: {normalized}", file=sys.stderr)
    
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


def generate_random_points(num_points, seed=42, area_sq_deg=9.6):
    """Generate random RA/Dec points within an area."""
    rng = np.random.default_rng(seed)
    
    side_length = np.sqrt(area_sq_deg)
    center_ra = 0.0
    center_dec = 0.0
    
    ras = rng.uniform(center_ra - side_length/2, center_ra + side_length/2, size=num_points)
    dec_min = np.degrees(np.arcsin(np.sin(np.radians(-side_length/2))))
    dec_max = np.degrees(np.arcsin(np.sin(np.radians(side_length/2))))
    decs = rng.uniform(dec_min, dec_max, size=num_points)
    
    return ras, decs


def run_profile(num_points=100, radius=1.5, seed=42, area_sq_deg=9.6):
    """Run the profiling with file tracking."""
    global opened_files
    opened_files = set()
    
    print("=" * 70)
    print("TRACKING ACTUAL h5py.File CALLS")
    print("=" * 70)
    print(f"Queries: {num_points}, Radius: {radius} arcsec, Seed: {seed}")
    print(f"Area constraint: {area_sq_deg} sq deg")
    print("-" * 70)
    
    # Install tracker BEFORE importing catsHTM modules
    original = install_tracker()
    
    try:
        from app.catsHTM.script import cone_search
        
        ras, decs = generate_random_points(num_points, seed, area_sq_deg)
        
        print(f"RA range: [{ras.min():.4f}, {ras.max():.4f}] deg")
        print(f"Dec range: [{decs.min():.4f}, {decs.max():.4f}] deg")
        print(f"\nRunning {num_points} queries...")
        
        times = []
        for i in range(num_points):
            ra = ras[i]
            dec = decs[i]
            
            start_time = time.time()
            try:
                CatDir = os.environ.get('CATSHTM_DIR', 
                                       f"s3://{os.environ['CATSHTM_S3_BUCKET']}/catsHTM2/")
                result = cone_search('GAIADR2', ra, dec, radius, 
                                     catalogs_dir=CatDir, verbose=0)
                elapsed = time.time() - start_time
                times.append(elapsed)
                
                if i % 10 == 0 or i < 3:
                    print(f"  Query {i+1:3d}: {elapsed*1000:7.1f}ms, rows={len(result)}")
            except Exception as e:
                elapsed = time.time() - start_time
                times.append(elapsed)
                print(f"  Query {i+1:3d}: ERROR - {e}")
        
        print("\n" + "-" * 70)
        print("RESULTS")
        print("-" * 70)
        print(f"Total queries: {num_points}")
        print(f"Unique S3 files opened: {len(opened_files)}")
        
        if times:
            print(f"Average time: {np.mean(times)*1000:.1f}ms")
            print(f"Min time: {np.min(times)*1000:.1f}ms")
            print(f"Max time: {np.max(times)*1000:.1f}ms")
        
        if opened_files:
            print(f"\nFiles opened:")
            for idx, f in enumerate(sorted(opened_files)):
                print(f"  {idx+1}. {f}")
            if len(opened_files) > 20:
                print(f"  ... and {len(opened_files) - 20} more")
        else:
            print("\nWARNING: No S3 files were detected!")
            print("This might mean:")
            print("  - Files are being cached by h5py internally")
            print("  - The CATSHTM_DIR is pointing to local files")
            print("  - h5py.File is being called indirectly")
        
        return len(opened_files)
        
    finally:
        restore_h5py()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("-n", type=int, default=100, help="Number of queries")
    parser.add_argument("--radius", type=float, default=1.5, help="Search radius in arcsec")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    parser.add_argument("--area", type=float, default=9.6, help="Area constraint in sq deg")
    args = parser.parse_args()
    
    run_profile(
        num_points=args.n,
        radius=args.radius,
        seed=args.seed,
        area_sq_deg=args.area
    )
