#!/usr/bin/env python3
"""
Analyze trixel access patterns for spatially correlated queries.
Tracks which trixels are queried, their overlaps, and clustering.
"""

import os
import sys
import math
import numpy as np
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


def analyze_trixel_cluster(trixel_ids):
    """Analyze clustering of trixel IDs."""
    if len(trixel_ids) <= 1:
        return {
            'unique_count': len(trixel_ids),
            'duplicates': 0,
            'range': 0,
            'median_gap': 0,
            'clusters': []
        }
    
    sorted_ids = np.sort(np.unique(trixel_ids))
    gaps = np.diff(sorted_ids)
    
    # Find clusters (sequences with gap <= threshold)
    cluster_threshold = 100  # Trixels within 100 of each other are considered a cluster
    clusters = []
    current_cluster = [int(sorted_ids[0])]
    
    for i in range(1, len(sorted_ids)):
        if gaps[i-1] <= cluster_threshold:
            current_cluster.append(int(sorted_ids[i]))
        else:
            clusters.append(current_cluster)
            current_cluster = [int(sorted_ids[i])]
    clusters.append(current_cluster)
    
    return {
        'unique_count': len(sorted_ids),
        'duplicate_count': len(trixel_ids) - len(sorted_ids),
        'range': int(sorted_ids[-1] - sorted_ids[0]),
        'median_gap': float(np.median(gaps)) if len(gaps) > 0 else 0,
        'mean_gap': float(np.mean(gaps)) if len(gaps) > 0 else 0,
        'cluster_count': len(clusters),
        'clusters': clusters,
        'largest_cluster_size': max(len(c) for c in clusters) if clusters else 0,
        'gap_histogram': dict(zip(*np.unique(gaps, return_counts=True))) if len(gaps) > 0 else {}
    }


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Analyze trixel access patterns')
    parser.add_argument('--samples', '-n', type=int, default=100, help='Number of queries (default: 100)')
    parser.add_argument('--box-size', type=float, default=10.0, help='Box size in degrees (default: 10)')
    parser.add_argument('--center-ra', type=float, default=100.0, help='Center RA in degrees (default: 100)')
    parser.add_argument('--center-dec', type=float, default=0.0, help='Center Dec in degrees (default: 0)')
    parser.add_argument('--radius', type=float, default=1.5, help='Search radius in arcsec (default: 1.5)')
    args = parser.parse_args()
    
    setup_s3_env()
    
    print("="*80)
    print("TRIXEL ACCESS PATTERN ANALYSIS")
    print("="*80)
    print(f"Configuration:")
    print(f"  Samples: {args.samples}")
    print(f"  Box: {args.box_size}° x {args.box_size}° centered at ({args.center_ra}°, {args.center_dec}°)")
    print(f"  Search radius: {args.radius}\"")
    print()
    
    # Load catalog
    print("Loading consolidated catalog...")
    cat = io_consolidated.ConsolidatedCatalog('s3://catalogs/catsHTM2.1/2MASS.hdf5')
    cat.open()
    
    # Generate points
    points = generate_spatial_box_points(
        args.center_ra, args.center_dec,
        args.box_size, args.box_size,
        args.samples, seed=42
    )
    
    print(f"Running {args.samples} queries...")
    
    # Track all trixel accesses
    all_trixel_ids = []
    per_query_trixels = []
    
    for i, (ra_deg, dec_deg) in enumerate(points):
        ra_rad = math.radians(ra_deg)
        dec_rad = math.radians(dec_deg)
        radius_rad = math.radians(args.radius / 3600)
        
        # HTM search
        trixel_ids = search_htm_ind(cat.index_data, ra_rad, dec_rad, radius_rad)
        trixel_ids_list = [int(tid) for tid in trixel_ids]
        
        all_trixel_ids.extend(trixel_ids_list)
        per_query_trixels.append(trixel_ids_list)
        
        if (i + 1) % 20 == 0:
            print(f"  Processed {i + 1}/{args.samples} queries")
    
    cat.close()
    
    print()
    print("="*80)
    print("RESULTS")
    print("="*80)
    
    # Basic statistics
    total_accesses = len(all_trixel_ids)
    unique_trixels = len(set(all_trixel_ids))
    duplicate_rate = (total_accesses - unique_trixels) / total_accesses * 100 if total_accesses > 0 else 0
    
    print(f"\nBasic Statistics:")
    print(f"  Total trixel accesses: {total_accesses}")
    print(f"  Unique trixels touched: {unique_trixels}")
    print(f"  Duplicate rate: {duplicate_rate:.1f}%")
    print(f"  Average trixels per query: {total_accesses / args.samples:.2f}")
    
    # Distribution of trixels per query
    counts_per_query = [len(t) for t in per_query_trixels]
    print(f"\nTrixels per Query:")
    print(f"  Min: {min(counts_per_query)}, Max: {max(counts_per_query)}, Mean: {np.mean(counts_per_query):.2f}")
    print(f"  Median: {np.median(counts_per_query):.1f}")
    
    # Histogram of trixels per query
    unique_counts, freq = np.unique(counts_per_query, return_counts=True)
    print(f"\n  Histogram (trixels/query -> frequency):")
    for count, freqs in zip(unique_counts, freq):
        print(f"    {count}: {freqs} queries")
    
    # Cluster analysis
    cluster_stats = analyze_trixel_cluster(all_trixel_ids)
    
    print(f"\nCluster Analysis:")
    print(f"  Range of trixel IDs: {cluster_stats['range']:,}")
    print(f"  Number of clusters (gap>{100}): {cluster_stats['cluster_count']}")
    print(f"  Largest cluster size: {cluster_stats['largest_cluster_size']}")
    print(f"  Mean gap between consecutive trixels: {cluster_stats['mean_gap']:.1f}")
    print(f"  Median gap between consecutive trixels: {cluster_stats['median_gap']:.1f}")
    
    if cluster_stats['clusters']:
        print(f"\n  Clusters (size >= 2):")
        for cluster in cluster_stats['clusters']:
            if len(cluster) >= 2:
                print(f"    [{cluster[0]:,} - {cluster[-1]:,}] : {len(cluster)} trixels")
    
    # Most frequently accessed trixels
    trixel_counts = {}  
    for tid in all_trixel_ids:
        trixel_counts[tid] = trixel_counts.get(tid, 0) + 1
    
    sorted_by_freq = sorted(trixel_counts.items(), key=lambda x: x[1], reverse=True)
    
    print(f"\nMost Frequently Accessed Trixels:")
    print(f"  Rank  Trixel ID    Frequency")
    print(f"  " + "-"*35)
    for rank, (trixel_id, count) in enumerate(sorted_by_freq[:20], 1):
        print(f"  {rank:2d}.   {trixel_id:>10,}    {count:>4d} times")
    
    # Gap histogram
    if cluster_stats['gap_histogram']:
        print(f"\nGap Size Histogram (between consecutive sorted trixels):")
        print(f"  Gap Size  Frequency")
        print(f"  " + "-"*25)
        for gap, count in sorted(cluster_stats['gap_histogram'].items())[:20]:
            print(f"  {gap:>7,}    {count:>4d}")
    
    print("\n" + "="*80)
    print("SUMMARY")
    print("="*80)
    
    # Calculate theoretical minimum files for legacy
    legacy_files = sum(len({tid // 100 for tid in q}) for q in per_query_trixels)
    
    print(f"Memory Efficiency:")
    print(f"  If all {unique_trixels} unique trixels were cached in memory:")
    print(f"    - Consolidated: Already in 1 file (optimal)")
    print(f"    - Legacy: Would need {legacy_files} file opens ({unique_trixels//100 + (1 if unique_trixels%100 else 0)} unique files)")
    print(f"  Actual legacy file opens: ~{legacy_files} (one per query group)")
    
    print(f"\nPotential Optimizations:")
    if duplicate_rate > 5:
        print(f"  ✓ High duplicate rate ({duplicate_rate:.1f}%) -> Application-level caching would help")
    else:
        print(f"  ✗ Low duplicate rate ({duplicate_rate:.1f}%) -> Limited benefit from caching")
    
    if cluster_stats['largest_cluster_size'] > 5:
        print(f"  ✓ Large clusters detected -> Batch queries could improve locality")
    else:
        print(f"  ✗ Small clusters -> Batch queries less effective")


if __name__ == "__main__":
    main()
