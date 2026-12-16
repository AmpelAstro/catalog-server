#!/usr/bin/env python
"""
Analyze how many data files exist and whether 100 queries could miss them all.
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


def analyze_index():
    """Parse the index file to understand trixel distribution."""
    index_path = f"{s3_base}GAIA/DR2/GAIADR2_htm.hdf5"
    
    print("Loading GAIA DR2 index...")
    with h5py.File(index_path, "r", driver="ros3") as f:
        index_data = np.array(f["GAIADR2_HTM"])
    
    print(f"Index shape: {index_data.shape}")
    print(f"Columns: {index_data.shape[0]}, Rows: {index_data.shape[1]}")
    
    # Column meanings from catsHTM convention:
    # Typically: [trixel_id, ra_min, ra_max, dec_min, dec_max, num_objects, file_offset, ...]
    trixel_ids = index_data[0, :]
    
    print(f"\nUnique trixels in index: {len(set(trixel_ids))}")
    print(f"Trixel ID range: {int(min(trixel_ids))} - {int(max(trixel_ids))}")
    
    # Count non-zero entries (populated trixels)
    populated_mask = index_data[5, :] > 0  # Assuming column 5 is num_objects
    populated_count = np.sum(populated_mask)
    
    print(f"Populated trixels: {populated_count}/{len(trixel_ids)}")
    
    return trixel_ids, populated_mask


def estimate_file_count():
    """Estimate number of data files from naming pattern."""
    # Standard catsHTM naming: GAIADR2_htm_NNNNNN.hdf5
    # Where NNNNNN is the base trixel divided by 100
    # Each file typically contains trixels in range [base, base+99]
    
    print("\n" + "=" * 70)
    print("FILE COUNT ESTIMATION")
    print("=" * 70)
    
    # Try to list files directly
    import subprocess
    
    # Use mc (minio client) to list
    try:
        result = subprocess.run(
            ["mc", "ls", "--recursive", "--summarize", 
             f"ampel-dev/catsHTM2/GAIA/DR2/",
             "--json"],
            capture_output=True, text=True, timeout=30
        )
        
        if result.returncode == 0:
            lines = result.stdout.strip().split('\n')
            file_count = len([l for l in lines if '.hdf5' in l and '_htm_' in l])
            print(f"Data files found: {file_count}")
            
            # Also count index files
            index_count = len([l for l in lines if '.hdf5' in l and '_htm.hdf5' in l and '_htm_' not in l])
            print(f"Index files found: {index_count}")
            return file_count
    except Exception as e:
        print(f"Could not list via mc: {e}")
    
    # Fallback: calculate from trixel IDs
    print("\nCalculating from expected naming pattern...")
    
    # HTM level 7 has 502,823,040 trixels total
    # But Gaia DR2 probably uses a coarser grid
    # Based on the filenames seen earlier: GAIADR2_htm_174700, GAIADR2_htm_387700, etc.
    # These suggest trixels in the 100,000-700,000 range
    
    # If files contain 100 trixels each (NNNN00-NNNN99)
    # And trixels go from ~100,000 to ~700,000
    # That's roughly 600,000 / 100 = 6,000 files
    
    print("From filename pattern GAIADR2_htm_NNNNxx.hdf5:")
    print("  Expected range: ~100,000 to ~700,000")
    print("  Files per 100 trixels: ~6,000 estimated")
    
    return None


def simulate_query_coverage(num_queries=100, area_sq_deg=9.6):
    """Simulate whether random queries within an area hit unique files."""
    print("\n" + "=" * 70)
    print("QUERY COVERAGE SIMULATION")
    print("=" * 70)
    
    # Total sky: 41,253 sq degrees
    # Area fraction: 9.6 / 41253 ≈ 0.000233 = 0.023%
    
    area_fraction = area_sq_deg / 41253.0
    print(f"Query area: {area_sq_deg} sq deg ({area_fraction*100:.3f}% of sky)")
    
    # Assume uniform trixel density
    # At HTM level ~17-18, each trixel covers ~0.0003 sq deg
    # So 9.6 sq deg ≈ 9.6 / 0.0003 ≈ 32,000 trixels potentially covered
    
    trixels_per_sqdeg = 10000  # Rough estimate for mid-range HTM levels
    potential_trixels_in_area = int(area_sq_deg * trixels_per_sqdeg)
    
    print(f"Potential trixels in {area_sq_deg} sq deg: ~{potential_trixels_in_area:,}")
    
    # If each file serves 100 trixels, and we randomly sample 100 points:
    files_needed = potential_trixels_in_area // 100
    print(f"Files serving this area: ~{files_needed:,}")
    
    # Probability calculation:
    # Birthday problem variant: probability of collision with N items in D bins
    # P(no collision) = product_{i=0}^{N-1} (D-i)/D
    
    # Conservative estimate: assume 6,000 total files
    total_files = 6000
    files_in_area = min(files_needed, total_files)
    
    prob_no_collision = 1.0
    for i in range(num_queries):
        prob_no_collision *= (files_in_area - i) / files_in_area
    
    prob_collision = 1.0 - prob_no_collision
    
    print(f"\nWith {num_queries} queries over ~{files_in_area:,} files:")
    print(f"  P(no duplicate files) = {prob_no_collision*100:.2f}%")
    print(f"  P(at least 1 duplicate) = {prob_collision*100:.2f}%")
    
    return prob_collision


def main():
    print("=" * 70)
    print("GAIA DR2 DATASET ANALYSIS")
    print("=" * 70)
    
    # Analyze index
    trixel_ids, populated_mask = analyze_index()
    
    # Estimate file count
    file_count = estimate_file_count()
    
    # Simulate coverage
    collision_prob = simulate_query_coverage()
    
    print("\n" + "=" * 70)
    print("CONCLUSION")
    print("=" * 70)
    
    if collision_prob < 0.01:
        print("❌ UNLIKELY: 100 queries hitting unique files suggests very sparse coverage")
        print("   OR the files are extremely fragmented")
    elif collision_prob < 0.5:
        print("⚠️  POSSIBLE: Moderate chance of hitting unique files")
    else:
        print("✅ LIKELY: Should expect file reuse with normal distributions")
    
    print(f"\nYour observation (102 unique files for 100 queries) implies:")
    print(f"  Either the query area spans many files (>100 distinct trixels)")
    print(f"  Or the data organization has very fine granularity")


if __name__ == "__main__":
    main()
