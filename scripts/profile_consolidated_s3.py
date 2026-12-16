#!/usr/bin/env python3
"""
Comprehensive profiler for consolidated format against production S3 storage.
Identifies where the bulk of time is spent in the query pipeline.
"""

import os
import sys
import time
import math
import argparse
import numpy as np
import h5py
from pathlib import Path
from collections import defaultdict

# Load environment variables from .env file
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

# Set up S3 environment for ROS3 VFD
os.environ.update({
    'AWS_ENDPOINT_URL': os.environ.get("CATSHTM_S3_ENDPOINT", 'https://ampel-s3.zeuthen.desy.de:8443'),
    'AWS_ACCESS_KEY_ID': os.environ.get("CATSHTM_S3_ACCESS_KEY", '${AWS_ACCESS_KEY_ID}'),
    'AWS_SECRET_ACCESS_KEY': os.environ.get("CATSHTM_S3_SECRET_KEY", '${AWS_SECRET_ACCESS_KEY}'),
    'AWS_DEFAULT_REGION': os.environ.get("CATSHTM_S3_REGION", 'us-east-1'),
    'H5ROSS3_PATH_STYLE': '1',
    'H5ROSS3_AUTH_METHOD': 'ENV_VAR'
})

sys.path.insert(0, '/Users/jakob/Documents/ZTF/catalog-server/app/catsHTM')

import celestial
import io_consolidated

# Constants for HTM search
SON_INDEX = np.arange(2, 6)
POLES_LONG_INDEX = np.arange(6, 11, 2)
POLES_LAT_INDEX = np.arange(7, 12, 2)


class TimingProfiler:
    """Collect timing statistics for different operations."""
    
    def __init__(self):
        self.timings = defaultdict(list)
        self.counts = defaultdict(int)
        self.total_time = 0.0
    
    def record(self, operation, duration):
        """Record timing for an operation."""
        self.timings[operation].append(duration)
        self.counts[operation] += 1
        self.total_time += duration
    
    def get_stats(self):
        """Get statistics for all recorded operations."""
        stats = {}
        for op, timings in self.timings.items():
            arr = np.array(timings)
            stats[op] = {
                'count': len(arr),
                'total': float(np.sum(arr)),
                'mean': float(np.mean(arr)),
                'std': float(np.std(arr)),
                'min': float(np.min(arr)),
                'max': float(np.max(arr)),
                'median': float(np.median(arr))
            }
        return stats
    
    def print_summary(self):
        """Print formatted timing summary."""
        stats = self.get_stats()
        
        print("\n" + "=" * 80)
        print("TIMING SUMMARY")
        print("=" * 80)
        
        # Sort by total time descending
        sorted_ops = sorted(stats.items(), key=lambda x: x[1]['total'], reverse=True)
        
        total_all = sum(s['total'] for s in stats.values())
        
        print(f"{'Operation':<30} {'Count':>8} {'Total(s)':>10} {'Mean(ms)':>10} {'%Time':>8}")
        print("-" * 80)
        
        for op, s in sorted_ops:
            pct = (s['total'] / total_all * 100) if total_all > 0 else 0
            print(f"{op:<30} {s['count']:>8} {s['total']:>10.3f} {s['mean']*1000:>10.2f} {pct:>7.1f}%")
        
        print("-" * 80)
        print(f"{'TOTAL':<30} {' ':<8} {total_all:>10.3f}")
        print("=" * 80)


def htm_search_cone(IndexFile_data, Long, Lat, Radius, Ind=None):
    """Recursive HTM cone search."""
    if Ind is None:
        Sons = np.arange(8)
    else:
        Sons = Ind.astype(int)
    ID = []
    Nsons = len(Sons)
    PolesLong = np.zeros((3, Nsons))
    PolesLat = np.zeros((3, Nsons))
    for i in range(Nsons):
        PolesLong[:, i] = IndexFile_data[POLES_LONG_INDEX, Sons[i]]
        PolesLat[:, i] = IndexFile_data[POLES_LAT_INDEX, Sons[i]]
    Flag = celestial.cone_in_polysphere(PolesLong, PolesLat, Long, Lat, Radius)
    for i in range(Nsons):
        if Flag[i] == 1:
            son_has_children = IndexFile_data[SON_INDEX, Sons[i]]
            if np.isnan(son_has_children).all():
                ID.append(Sons[i])
            else:
                ChildIndices = son_has_children - 1.0
                ID.extend(htm_search_cone(IndexFile_data, Long, Lat, Radius, Ind=ChildIndices))
    return ID


def search_htm_ind(IndexFile_data, Long, Lat, Radius):
    """Perform HTM index search."""
    ID = htm_search_cone(IndexFile_data, Long, Lat, Radius)
    ID_array = np.array(ID, dtype=int)
    ID_array = ID_array + 1
    ID_w_sources = ID_array[IndexFile_data[12, (ID_array - 1).astype(int)] > 0]
    return ID_w_sources


def generate_spatial_box_points(center_ra, center_dec, width_deg, height_deg, num_samples, seed=42):
    """Generate random points within a rectangular box on the sky."""
    rng = np.random.default_rng(seed)
    ra_min = center_ra - width_deg / 2
    ra_max = center_ra + width_deg / 2
    dec_min = center_dec - height_deg / 2
    dec_max = center_dec + height_deg / 2
    ras = rng.uniform(ra_min, ra_max, num_samples)
    decs = rng.uniform(dec_min, dec_max, num_samples)
    return list(zip(ras, decs))


def profile_single_query(cat, ra_deg, dec_deg, radius_asec, profiler):
    """Profile a single query with detailed timing breakdown."""
    ra_rad = math.radians(ra_deg)
    dec_rad = math.radians(dec_deg)
    radius_rad = math.radians(radius_asec / 3600)
    
    # Time HTM search
    t0 = time.perf_counter()
    trixel_ids = search_htm_ind(cat.index_data, ra_rad, dec_rad, radius_rad)
    htmtime = time.perf_counter() - t0
    profiler.record('htm_search', htmtime)
    
    # Time individual trixel data loads
    all_results = []
    num_trixels = len(trixel_ids)
    profiler.record('num_trixels_found', num_trixels)
    
    for i, tid in enumerate(trixel_ids):
        try:
            t0 = time.perf_counter()
            data = cat.get_trixel_data(int(tid))
            loaddata = time.perf_counter() - t0
            profiler.record(f'trixel_load_{tid}', loaddata)
            profiler.record('trixel_load', loaddata)
            all_results.append(data)
        except (KeyError, ValueError) as e:
            profiler.record('trixel_errors', 1)
            pass
    
    # Time concatenation
    t0 = time.perf_counter()
    if not all_results:
        cat_data = np.empty((0, cat.num_columns))
    else:
        cat_data = np.vstack(all_results)
    concat_time = time.perf_counter() - t0
    profiler.record('concatenate', concat_time)
    
    # Time filtering
    t0 = time.perf_counter()
    D = celestial.sphere_distance_fast(ra_rad, dec_rad, cat_data[:, 0], cat_data[:, 1])
    filtered_data = cat_data[D < radius_rad, :]
    filter_time = time.perf_counter() - t0
    profiler.record('filter', filter_time)
    
    profiler.record('stars_returned', len(filtered_data))
    
    return len(filtered_data)


def profile_with_cprofile(cat, points, radius_asec, num_queries):
    """Profile using Python's cProfile for detailed function-level timing."""
    import cProfile
    import pstats
    from io import StringIO
    
    print("\n" + "=" * 80)
    print("CPROFILE ANALYSIS")
    print("=" * 80)
    
    def run_queries():
        total_stars = 0
        for ra, dec in points[:num_queries]:
            ra_rad = math.radians(ra)
            dec_rad = math.radians(dec)
            radius_rad = math.radians(radius_asec / 3600)
            
            trixel_ids = search_htm_ind(cat.index_data, ra_rad, dec_rad, radius_rad)
            
            all_results = []
            for tid in trixel_ids:
                try:
                    data = cat.get_trixel_data(int(tid))
                    all_results.append(data)
                except (KeyError, ValueError):
                    pass
            
            if not all_results:
                cat_data = np.empty((0, cat.num_columns))
            else:
                cat_data = np.vstack(all_results)
            
            D = celestial.sphere_distance_fast(ra_rad, dec_rad, cat_data[:, 0], cat_data[:, 1])
            cat_data = cat_data[D < radius_rad, :]
            total_stars += len(cat_data)
        
        return total_stars
    
    pr = cProfile.Profile()
    pr.enable()
    
    total_stars = run_queries()
    
    pr.disable()
    
    s = StringIO()
    ps = pstats.Stats(pr, stream=s).sort_stats('cumulative')
    ps.print_stats(30)  # Top 30 functions
    
    print(s.getvalue())
    print(f"\nTotal stars found: {total_stars}")
    
    return total_stars


def analyze_s3_overhead(profiler):
    """Analyze S3-specific overhead from timing data."""
    stats = profiler.get_stats()
    
    print("\n" + "=" * 80)
    print("S3 OVERHEAD ANALYSIS")
    print("=" * 80)
    
    # Calculate average time per trixel load
    if 'trixel_load' in stats:
        tl_stats = stats['trixel_load']
        avg_per_trixel = tl_stats['mean'] * 1000  # Convert to ms
        print(f"Average time per trixel load: {avg_per_trixel:.2f} ms")
        
        # Estimate network overhead (assuming ~100Mbps typical)
        # This is rough estimate - actual network speed varies
        estimated_network_speed_mbps = 100
        avg_bytes_per_trixel = 100000  # Rough estimate
        estimated_transfer_time_ms = (avg_bytes_per_trixel * 8 / 1000000) * 1000
        estimated_processing_overhead = avg_per_trixel - estimated_transfer_time_ms
        
        print(f"Estimated transfer time (@100Mbps): ~{estimated_transfer_time_ms:.1f} ms")
        print(f"Estimated processing overhead: ~{estimated_processing_overhead:.1f} ms")
    
    # Compare HTM search vs data loading
    if 'htm_search' in stats and 'trixel_load' in stats:
        htmtime_total = stats['htm_search']['total']
        loadtime_total = stats['trixel_load']['total']
        ratio = loadtime_total / htmtime_total if htmtime_total > 0 else float('inf')
        
        print(f"\nHTM Search vs Data Loading Ratio: {ratio:.2f}x")
        print(f"Data loading is {ratio:.1f}x slower than HTM search")
        
        if ratio > 10:
            print("⚠️  BOTTLENECK: Data loading dominates - likely S3/network bound")
        elif ratio > 3:
            print("⚠️  WARNING: Data loading significant - check S3 latency")
        else:
            print("✓ Balanced: Both components contribute reasonably")
    
    print("=" * 80)


def main():
    parser = argparse.ArgumentParser(description='Profile consolidated format against S3')
    parser.add_argument('--samples', '-n', type=int, default=50, 
                       help='Number of queries (default: 50)')
    parser.add_argument('--box-size', type=float, default=5.0, 
                       help='Box size in degrees (default: 5)')
    parser.add_argument('--center-ra', type=float, default=100.0, 
                       help='Center RA in degrees (default: 100)')
    parser.add_argument('--center-dec', type=float, default=0.0, 
                       help='Center Dec in degrees (default: 0)')
    parser.add_argument('--radius', type=float, default=1.5, 
                       help='Search radius in arcsec (default: 1.5)')
    parser.add_argument('--catalog', type=str, default='2MASS', 
                       help='Catalog to profile (default: 2MASS)')
    parser.add_argument('--cprofile', action='store_true', 
                       help='Use cProfile for detailed function-level timing')
    parser.add_argument('--verbose', '-v', action='store_true', 
                       help='Show verbose per-query timing')
    
    args = parser.parse_args()
    
    # Map catalog names to S3 paths
    catalog_paths = {
        '2MASS': 's3://catalogs/catsHTM2.1/2MASS.hdf5',
        'GAIADR2': 's3://catalogs/catsHTM2/GAIA/DR2/GAIADR2.hdf5',
    }
    
    catalog_path = catalog_paths.get(args.catalog, args.catalog)
    
    print("=" * 80)
    print(f"CONSOLIDATED FORMAT S3 PROFILER")
    print("=" * 80)
    print(f"Catalog: {args.catalog}")
    print(f"Path: {catalog_path}")
    print(f"Samples: {args.samples}")
    print(f"Radius: {args.radius} arcsec")
    print(f"Box size: {args.box_size}° × {args.box_size}°")
    print(f"Center: RA={args.center_ra}°, Dec={args.center_dec}°")
    
    # Setup catalog
    print(f"\nInitializing catalog...")
    setup_start = time.perf_counter()
    
    cat = io_consolidated.ConsolidatedCatalog(catalog_path)
    cat.open()
    
    setup_time = time.perf_counter() - setup_start
    print(f"Catalog initialization: {setup_time:.3f}s")
    print(f"Catalog contains {cat.num_trixels} trixels with {cat.total_stars} stars")
    
    # Generate points
    print(f"\nGenerating {args.samples} random query points...")
    points = generate_spatial_box_points(
        args.center_ra, args.center_dec,
        args.box_size, args.box_size,
        args.samples, seed=42
    )
    
    # Run profiling
    profiler = TimingProfiler()
    
    print(f"\nRunning {args.samples} queries...")
    print("-" * 80)
    
    # Warm up
    warmup_points = points[:3]
    for ra, dec in warmup_points:
        profile_single_query(cat, ra, dec, args.radius, profiler)
    
    # Clear warmup data
    profiler = TimingProfiler()
    
    # Profile main queries
    total_stars = 0
    for i, (ra, dec) in enumerate(points):
        stars = profile_single_query(cat, ra, dec, args.radius, profiler)
        total_stars += stars
        
        if args.verbose and (i % 10 == 0 or i == len(points) - 1):
            print(f"Query {i+1}/{len(points)}: {stars} stars")
    
    print(f"\nTotal stars found across all queries: {total_stars}")
    
    # Print timing summary
    profiler.print_summary()
    
    # Analyze S3 overhead
    analyze_s3_overhead(profiler)
    
    # Optionally run cProfile
    if args.cprofile:
        print("\n" + "=" * 80)
        print("RUNNING CPROFILE FOR DETAILED FUNCTION-LEVEL TIMING")
        print("=" * 80)
        profile_with_cprofile(cat, points, args.radius, min(20, args.samples))  # Limited for detail
    
    cat.close()
    
    print("\n" + "=" * 80)
    print("PROFILING COMPLETE")
    print("=" * 80)


if __name__ == "__main__":
    main()
