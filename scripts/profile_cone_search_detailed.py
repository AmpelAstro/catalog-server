#!/usr/bin/env python
"""
Detailed profiling script for CATSHTM cone search performance.

Tracks file/dataset access patterns across multiple queries.

Usage:
    python profile_cone_search_detailed.py --random 100 --area 9.6 1.5 --seed 42
"""

import os
import sys
import time
import math
from collections import Counter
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

# Set CATSHTM_DIR to S3 base
s3_base = f"s3://{os.environ['CATSHTM_S3_BUCKET']}/catsHTM2/"
os.environ["CATSHTM_DIR"] = s3_base

# Patch load_hdf5_dataset to track accesses
from app.catsHTM import io
original_load_hdf5_dataset = io.load_hdf5_dataset
access_counter = Counter()

def tracking_load_hdf5_dataset(file_path, dataset_name):
    """Wrapper that tracks file/dataset accesses."""
    key = (file_path, dataset_name)
    access_counter[key] += 1
    return original_load_hdf5_dataset(file_path, dataset_name)

# Monkey patch
io.load_hdf5_dataset = tracking_load_hdf5_dataset

from app.catsHTM.script import cone_search


def generate_random_point(center_ra=0.0, center_dec=0.0, area_sq_deg=None):
    """Generate a random (RA, Dec) point."""
    import random
    
    if area_sq_deg is None:
        ra = random.uniform(0, 360)
        sin_dec = random.uniform(-1, 1)
        dec = math.degrees(math.asin(sin_dec))
        return ra, dec
    else:
        side_deg = math.sqrt(area_sq_deg)
        half_side = side_deg / 2
        delta_ra = random.uniform(-half_side, half_side)
        delta_dec = random.uniform(-half_side, half_side)
        ra = (center_ra + delta_ra) % 360
        dec = max(-90, min(90, center_dec + delta_dec))
        return ra, dec


def main():
    import argparse
    
    parser = argparse.ArgumentParser(description="Detailed CATSHTM profiling")
    parser.add_argument("radius", type=float, nargs="?", default=100.0,
                       help="Search radius in arcseconds (default: 100)")
    parser.add_argument("--random", "-n", type=int, metavar="N",
                       help="Run N queries at random positions")
    parser.add_argument("--area", type=float, metavar="SQ_DEG",
                       help="Area in square degrees for random box (default: full sphere)")
    parser.add_argument("--seed", type=int, default=None,
                       help="Random seed for reproducibility")
    args = parser.parse_args()
    
    import random
    if args.seed is not None:
        random.seed(args.seed)
    
    if not args.random:
        print("Please specify --random N")
        sys.exit(1)
    
    area_desc = f"{args.area} sq deg box at (0,0)" if args.area else "full sphere"
    print(f"Running {args.random} random cone searches over {area_desc}")
    print(f"Radius: {args.radius} arcsec")
    print("=" * 70)
    
    # Clear counter
    access_counter.clear()
    
    times = []
    for i in range(args.random):
        ra, dec = generate_random_point(center_ra=0.0, center_dec=0.0, area_sq_deg=args.area)
        start = time.perf_counter()
        cat_onlycone, ColCell, ColUnits = cone_search(
            "GAIADR2", ra, dec, args.radius, catalogs_dir=s3_base, verbose=False
        )
        elapsed = time.perf_counter() - start
        times.append(elapsed)
        num_objects = len(cat_onlycone) if cat_onlycone is not None and cat_onlycone.size > 0 else 0
        
        if i < 5 or i >= args.random - 5:
            print(f"Point {i+1:3d}: RA={ra:7.2f}°, Dec={dec:+7.2f}° | {elapsed:.3f}s | {num_objects} objects")
    
    print("-" * 70)
    avg_time = sum(times) / len(times)
    min_time = min(times)
    max_time = max(times)
    print(f"Average time: {avg_time:.3f}s")
    print(f"Min time: {min_time:.3f}s")
    print(f"Max time: {max_time:.3f}s")
    
    # Access statistics
    print("\n" + "=" * 70)
    print("FILE/DATASET ACCESS STATISTICS")
    print("=" * 70)
    
    total_accesses = sum(access_counter.values())
    unique_files = len(access_counter)
    
    print(f"Total accesses: {total_accesses}")
    print(f"Unique files/datasets: {unique_files}")
    
    # Count duplicates
    duplicate_count = sum(count - 1 for count in access_counter.values() if count > 1)
    print(f"Duplicate accesses: {duplicate_count}")
    
    if duplicate_count > 0:
        print(f"\nFiles/datasets accessed MORE THAN ONCE:")
        for (file_path, dataset), count in access_counter.most_common():
            if count > 1:
                print(f"  {count}x: {file_path}::{dataset}")
    else:
        print("\nNo files/datasets were accessed more than once.")
    
    # Top accessed
    print(f"\nTop 10 most accessed files/datasets:")
    for (file_path, dataset), count in access_counter.most_common(10):
        print(f"  {count}x: {file_path}::{dataset}")


if __name__ == "__main__":
    main()
