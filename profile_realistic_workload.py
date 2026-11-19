#!/usr/bin/env python3
"""
Realistic workload profiler: spatially correlated queries in a 10x10 degree box.

Profiles consolidated vs legacy 2MASS format with:
- Random points within a 10x10 degree box
- Configurable number of samples (default: 10)
- Small radius (1.5 arcsec) typical of astronomical queries
- Measures total throughput and per-query stats
"""

import argparse
import math
import numpy as np
import os
import sys
import time
import h5py

try:
    import hdf5plugin
except ImportError:
    pass

sys.path.insert(0, '/Users/jakob/Documents/ZTF/catalog-server/app/catsHTM')

import celestial
import io_consolidated

# Constants
SON_INDEX = np.arange(2, 6)
POLES_LONG_INDEX = np.arange(6, 11, 2)
POLES_LAT_INDEX = np.arange(7, 12, 2)


def setup_s3_env():
    os.environ.update({
        'AWS_ENDPOINT_URL': 'https://ampel-s3.zeuthen.desy.de:8443',
        'AWS_ACCESS_KEY_ID': 'catalog-writer',
        'AWS_SECRET_ACCESS_KEY': '98BvJQog/sC3jDNC8wQTSInQontUIU0J8m/d4k5K',
        'AWS_DEFAULT_REGION': 'us-east-1',
        'H5ROSS3_PATH_STYLE': '1',
        'H5ROSS3_AUTH_METHOD': 'ENV_VAR'
    })


def htm_search_cone(IndexFile_data, Long, Lat, Radius, Ind=None):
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
    ID = htm_search_cone(IndexFile_data, Long, Lat, Radius)
    ID_array = np.array(ID, dtype=int)
    ID_array = ID_array + 1
    ID_w_sources = ID_array[IndexFile_data[12, (ID_array - 1).astype(int)] > 0]
    return ID_w_sources


class LegacyEngine:
    """Legacy format query engine."""
    
    def __init__(self):
        self.index_data = None
        self.stats = {
            'total_time': 0.0,
            'total_htm_time': 0.0,
            'total_io_time': 0.0,
            'total_filter_time': 0.0,
            'files_opened': 0,
            'total_bytes': 0,
            'queries': 0,
            'unique_files': set()
        }
    
    def load_index(self):
        if self.index_data is None:
            index_uri = 's3://catalogs/catsHTM2/2MASS/TMASS_htm.hdf5'
            with h5py.File(index_uri, 'r', driver='ros3') as f:
                self.index_data = np.array(f['TMASS_HTM'])
        return self.index_data
    
    def reset_stats(self):
        self.stats = {
            'total_time': 0.0,
            'total_htm_time': 0.0,
            'total_io_time': 0.0,
            'total_filter_time': 0.0,
            'files_opened': 0,
            'total_bytes': 0,
            'queries': 0,
            'unique_files': set()
        }
    
    def query(self, ra_deg, dec_deg, radius_asec):
        index_data = self.load_index()
        ra_rad = math.radians(ra_deg)
        dec_rad = math.radians(dec_deg)
        radius_rad = math.radians(radius_asec / 3600)
        
        # HTM search
        htm_start = time.perf_counter()
        trixel_ids_node = htm_search_cone(index_data, ra_rad, dec_rad, radius_rad)
        trixel_ids = np.array(trixel_ids_node, dtype=int) + 1
        htm_time = time.perf_counter() - htm_start
        
        # Load data
        io_start = time.perf_counter()
        all_results = []
        for tid in trixel_ids:
            file_start = (tid // 100) * 100
            trixel_uri = f's3://catalogs/catsHTM2/2MASS/TMASS_htm_{file_start:06d}.hdf5'
            dataset_name = f'htm_{tid:06d}'
            
            self.stats['files_opened'] += 1
            self.stats['unique_files'].add(trixel_uri)
            
            try:
                with h5py.File(trixel_uri, 'r', driver='ros3') as tf:
                    if dataset_name in tf:
                        data = np.array(tf[dataset_name])
                        bytes_read = data.nbytes
                        self.stats['total_bytes'] += bytes_read
                        if data.ndim == 2:
                            all_results.append(data.T)
            except Exception:
                pass
        io_time = time.perf_counter() - io_start
        
        if not all_results:
            cat_data = np.empty((0, 10))
        else:
            cat_data = np.vstack(all_results)
        
        # Filter
        filter_start = time.perf_counter()
        D = celestial.sphere_distance_fast(ra_rad, dec_rad, cat_data[:, 0], cat_data[:, 1])
        cat_data = cat_data[D < radius_rad, :]
        filter_time = time.perf_counter() - filter_start
        
        total_time = time.perf_counter() - htm_start
        
        self.stats['total_time'] += total_time
        self.stats['total_htm_time'] += htm_time
        self.stats['total_io_time'] += io_time
        self.stats['total_filter_time'] += filter_time
        self.stats['queries'] += 1
        
        return len(cat_data), total_time


class ConsolidatedEngine:
    """Consolidated format query engine."""
    
    def __init__(self):
        self.cat = None
        self.stats = {
            'total_time': 0.0,
            'total_htm_time': 0.0,
            'total_io_time': 0.0,
            'total_filter_time': 0.0,
            'files_opened': 0,
            'total_bytes': 0,
            'queries': 0,
            'unique_files': set()
        }
    
    def open(self):
        if self.cat is None:
            uri = 's3://catalogs/catsHTM2.1/2MASS.hdf5'
            self.cat = io_consolidated.ConsolidatedCatalog(uri)
            self.cat.open()
            self.stats['files_opened'] = 1
            self.stats['unique_files'].add(uri)
        return self.cat
    
    def close(self):
        if self.cat:
            self.cat.close()
            self.cat = None
    
    def reset_stats(self):
        self.stats = {
            'total_time': 0.0,
            'total_htm_time': 0.0,
            'total_io_time': 0.0,
            'total_filter_time': 0.0,
            'files_opened': 1 if self.cat else 0,
            'total_bytes': 0,
            'queries': 0,
            'unique_files': {'s3://catalogs/catsHTM2.1/2MASS.hdf5'} if self.cat else set()
        }
    
    def query(self, ra_deg, dec_deg, radius_asec):
        cat = self.open()
        ra_rad = math.radians(ra_deg)
        dec_rad = math.radians(dec_deg)
        radius_rad = math.radians(radius_asec / 3600)
        
        # HTM search
        htm_start = time.perf_counter()
        trixel_ids = search_htm_ind(cat.index_data, ra_rad, dec_rad, radius_rad)
        htm_time = time.perf_counter() - htm_start
        
        # Load data
        io_start = time.perf_counter()
        all_results = []
        for tid in trixel_ids:
            try:
                data = cat.get_trixel_data(int(tid))
                bytes_read = data.nbytes
                self.stats['total_bytes'] += bytes_read
                all_results.append(data)
            except (KeyError, ValueError):
                pass
        io_time = time.perf_counter() - io_start
        
        if not all_results:
            cat_data = np.empty((0, cat.num_columns))
        else:
            cat_data = np.vstack(all_results)
        
        # Filter
        filter_start = time.perf_counter()
        D = celestial.sphere_distance_fast(ra_rad, dec_rad, cat_data[:, 0], cat_data[:, 1])
        cat_data = cat_data[D < radius_rad, :]
        filter_time = time.perf_counter() - filter_start
        
        total_time = time.perf_counter() - htm_start
        
        self.stats['total_time'] += total_time
        self.stats['total_htm_time'] += htm_time
        self.stats['total_io_time'] += io_time
        self.stats['total_filter_time'] += filter_time
        self.stats['queries'] += 1
        
        return len(cat_data), total_time


def generate_spatial_box_points(center_ra, center_dec, width_deg, height_deg, num_samples, seed=42):
    """Generate random points within a rectangular box on the sky."""
    rng = np.random.default_rng(seed)
    
    # Generate uniform distribution in RA and Dec
    ra_min = center_ra - width_deg / 2
    ra_max = center_ra + width_deg / 2
    dec_min = center_dec - height_deg / 2
    dec_max = center_dec + height_deg / 2
    
    ras = rng.uniform(ra_min, ra_max, num_samples)
    decs = rng.uniform(dec_min, dec_max, num_samples)
    
    return list(zip(ras, decs))


def format_time(seconds):
    if seconds < 0.001:
        return f"{seconds * 1_000_000:.1f}µs"
    elif seconds < 1:
        return f"{seconds * 1000:.2f}ms"
    else:
        return f"{seconds:.3f}s"


def format_bytes(nbytes):
    if nbytes < 1024:
        return f"{nbytes}B"
    elif nbytes < 1024 * 1024:
        return f"{nbytes / 1024:.1f}KB"
    else:
        return f"{nbytes / (1024 * 1024):.2f}MB"


def print_engine_stats(label, stats):
    """Print formatted statistics for an engine."""
    n = stats['queries']
    if n == 0:
        return
    
    avg_total = stats['total_time'] / n
    avg_htm = stats['total_htm_time'] / n
    avg_io = stats['total_io_time'] / n
    avg_filter = stats['total_filter_time'] / n
    
    print(f"  {label}:")
    print(f"    Queries: {n}")
    print(f"    Unique files opened: {len(stats['unique_files'])}")
    print(f"    Total data read: {format_bytes(stats['total_bytes'])}")
    print(f"    Average per query:")
    print(f"      Total: {format_time(avg_total)}")
    print(f"      HTM search: {format_time(avg_htm)}")
    print(f"      I/O: {format_time(avg_io)}")
    print(f"      Filter: {format_time(avg_filter)}")


def main():
    parser = argparse.ArgumentParser(description='Profile realistic workload')
    parser.add_argument('--samples', '-n', type=int, default=10, help='Number of queries (default: 10)')
    parser.add_argument('--box-size', type=float, default=10.0, help='Box size in degrees (default: 10)')
    parser.add_argument('--center-ra', type=float, default=100.0, help='Center RA in degrees (default: 100)')
    parser.add_argument('--center-dec', type=float, default=0.0, help='Center Dec in degrees (default: 0)')
    parser.add_argument('--radius', type=float, default=1.5, help='Search radius in arcsec (default: 1.5)')
    args = parser.parse_args()
    
    setup_s3_env()
    
    print("="*80)
    print("REALISTIC WORKLOAD PROFILE")
    print("="*80)
    print(f"Configuration:")
    print(f"  Samples: {args.samples}")
    print(f"  Box: {args.box_size}° x {args.box_size}° centered at ({args.center_ra}°, {args.center_dec}°)")
    print(f"  Search radius: {args.radius}\"")
    print()
    
    # Generate points
    points = generate_spatial_box_points(
        args.center_ra, args.center_dec,
        args.box_size, args.box_size,
        args.samples, seed=42
    )
    
    print(f"Generated {len(points)} random points within the box")
    print()
    
    # Initialize engines
    legacy_engine = LegacyEngine()
    consolid_engine = ConsolidatedEngine()
    
    # Warm up caches
    print("Warming up caches...")
    legacy_engine.load_index()
    consolid_engine.open()
    print("  Cache warmup complete")
    print()
    
    # Reset stats after warmup
    legacy_engine.reset_stats()
    consolid_engine.reset_stats()
    
    # Run queries
    print("Running queries...")
    query_times_legacy = []
    query_times_consolid = []
    star_counts_legacy = []
    star_counts_consolid = []
    
    for i, (ra_deg, dec_deg) in enumerate(points):
        # Legacy
        stars_legacy, time_legacy = legacy_engine.query(ra_deg, dec_deg, args.radius)
        query_times_legacy.append(time_legacy)
        star_counts_legacy.append(stars_legacy)
        
        # Consolidated
        stars_consolid, time_consolid = consolid_engine.query(ra_deg, dec_deg, args.radius)
        query_times_consolid.append(time_consolid)
        star_counts_consolid.append(stars_consolid)
        
        if (i + 1) % 5 == 0 or i == len(points) - 1:
            print(f"  Completed {i + 1}/{len(points)} queries")
    
    print()
    
    # Print results
    print("="*80)
    print("RESULTS")
    print("="*80)
    
    print("\nQuery Statistics:")
    print(f"  Legacy: min={min(query_times_legacy)*1000:.1f}ms, max={max(query_times_legacy)*1000:.1f}ms, mean={sum(query_times_legacy)/len(query_times_legacy)*1000:.1f}ms")
    print(f"  Consolidated: min={min(query_times_consolid)*1000:.1f}ms, max={max(query_times_consolid)*1000:.1f}ms, mean={sum(query_times_consolid)/len(query_times_consolid)*1000:.1f}ms")
    print()
    
    print("Star Counts:")
    print(f"  Legacy: min={min(star_counts_legacy)}, max={max(star_counts_legacy)}, mean={sum(star_counts_legacy)/len(star_counts_legacy):.1f}")
    print(f"  Consolidated: min={min(star_counts_consolid)}, max={max(star_counts_consolid)}, mean={sum(star_counts_consolid)/len(star_counts_consolid):.1f}")
    print()
    
    print("\nDetailed Engine Statistics:")
    print_engine_stats("Legacy", legacy_engine.stats)
    print()
    print_engine_stats("Consolidated", consolid_engine.stats)
    print()
    
    # Throughput calculation
    total_legacy = legacy_engine.stats['total_time']
    total_consolid = consolid_engine.stats['total_time']
    speedup = total_legacy / total_consolid if total_consolid > 0 else float('inf')
    
    print("="*80)
    print("THROUGHPUT SUMMARY")
    print("="*80)
    print(f"  Total time (Legacy): {format_time(total_legacy)}")
    print(f"  Total time (Consolidated): {format_time(total_consolid)}")
    print(f"  Speedup: {speedup:.2f}x {'FASTER' if speedup > 1 else 'SLOWER'}")
    print(f"  Queries per second (Legacy): {args.samples / total_legacy:.2f}")
    print(f"  Queries per second (Consolidated): {args.samples / total_consolid:.2f}")
    print("="*80)
    
    # Cleanup
    consolid_engine.close()
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
