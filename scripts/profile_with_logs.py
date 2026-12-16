#!/usr/bin/env python
"""
Profile cone_search with ROS3 VFD debug logging to see actual file opens.
"""

import os
import sys
import time
import re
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
os.environ["HDF5_ROS3_VFD_DEBUG"] = "1"

sys.path.insert(0, str(Path(__file__).parent))

from app.catsHTM.script import cone_search


def extract_file_opens(log_text):
    """Extract file open operations from ROS3 debug logs."""
    file_patterns = [
        r'(s3://[^\s]+\.hdf5)',
        r's3://[^\s/]+/[^\s]+\.hdf5',
    ]
    
    opened_files = set()
    for pattern in file_patterns:
        matches = re.findall(pattern, log_text, re.IGNORECASE)
        for m in matches:
            clean = m.strip('"\\')
            if clean.endswith('.hdf5') or '/catsHTM2/' in clean:
                opened_files.add(clean)
    
    return opened_files


class LogCapture:
    """Capture stderr output."""
    def __init__(self, original_stderr):
        self.lines = []
        self.original = original_stderr
    
    def write(self, text):
        self.lines.append(str(text))
        self.original.write(text)
    
    def flush(self):
        self.original.flush()


def run_single_query(ra, dec, radius):
    """Run a single cone search."""
    CatDir = os.environ.get('CATSHTM_DIR', 
                           f"s3://{os.environ['CATSHTM_S3_BUCKET']}/catsHTM2/")
    
    start_time = time.time()
    try:
        result = cone_search(CatDir, ra, dec, radius, verbosity=0)
        elapsed = time.time() - start_time
        return {'status': 'success', 'time': elapsed, 'rows': len(result)}
    except Exception as e:
        elapsed = time.time() - start_time
        return {'status': 'error', 'time': elapsed, 'error': str(e)}


def profile_with_debug_logs(num_points=100, radius=1.5, seed=42, area_sq_deg=9.6):
    """Run profiled queries while capturing ROS3 debug output."""
    print("=" * 70)
    print("PROFILING WITH ROS3 DEBUG LOGS")
    print("=" * 70)
    print(f"Queries: {num_points}, Radius: {radius} arcsec, Seed: {seed}")
    print(f"Area constraint: {area_sq_deg} sq deg")
    print("-" * 70)
    
    # Generate random points within the area
    rng = np.random.default_rng(seed)
    
    side_length = np.sqrt(area_sq_deg)
    center_ra = 0.0
    center_dec = 0.0
    
    ras = rng.uniform(center_ra - side_length/2, center_ra + side_length/2, size=num_points)
    dec_min = np.degrees(np.arcsin(np.sin(np.radians(-side_length/2))))
    dec_max = np.degrees(np.arcsin(np.sin(np.radians(side_length/2))))
    decs = rng.uniform(dec_min, dec_max, size=num_points)
    
    print(f"RA range: [{ras.min():.4f}, {ras.max():.4f}] deg")
    print(f"Dec range: [{decs.min():.4f}, {decs.max():.4f}] deg")
    
    all_files_accessed = set()
    times = []
    
    print(f"\nRunning {num_points} queries...")
    
    for i in range(num_points):
        ra = ras[i]
        dec = decs[i]
        
        old_stderr = sys.stderr
        log_capture = LogCapture(old_stderr)
        sys.stderr = log_capture
        
        try:
            result = run_single_query(ra, dec, radius)
            times.append(result['time'])
            
            log_text = '\n'.join(log_capture.lines)
            files_this_query = extract_file_opens(log_text)
            all_files_accessed.update(files_this_query)
            
            if files_this_query:
                print(f"  Query {i+1:3d}: {result['time']*1000:7.1f}ms, "
                      f"files: {len(files_this_query)}")
            elif i % 10 == 0:
                print(f"  Query {i+1:3d}: {result['time']*1000:7.1f}ms")
        finally:
            sys.stderr = old_stderr
    
    print("\n" + "-" * 70)
    print("RESULTS")
    print("-" * 70)
    print(f"Total queries: {num_points}")
    print(f"Unique files accessed: {len(all_files_accessed)}")
    if times:
        print(f"Average time: {np.mean(times)*1000:.1f}ms")
        print(f"Min time: {np.min(times)*1000:.1f}ms")
        print(f"Max time: {np.max(times)*1000:.1f}ms")
    
    if all_files_accessed:
        print(f"\nFiles accessed:")
        for idx, f in enumerate(sorted(all_files_accessed)):
            print(f"  {idx+1}. {f}")
        if len(all_files_accessed) > 20:
            print(f"  ... and {len(all_files_accessed) - 20} more")
    else:
        print("\nNo file access logged (ROS3 debug may not be outputting to stderr)")
    
    return len(all_files_accessed)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("-n", type=int, default=100, help="Number of queries")
    parser.add_argument("--radius", type=float, default=1.5, help="Search radius in arcsec")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    parser.add_argument("--area", type=float, default=9.6, help="Area constraint in sq deg")
    args = parser.parse_args()
    
    profile_with_debug_logs(
        num_points=args.n,
        radius=args.radius,
        seed=args.seed,
        area_sq_deg=args.area
    )
