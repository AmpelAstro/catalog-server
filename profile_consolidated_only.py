#!/usr/bin/env python3
"""
Focused profiler for consolidated format only.
Optimized for use with cProfile to identify bottlenecks.
"""

import os
import sys
import time
import math
import argparse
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


def run_query(cat, ra_deg, dec_deg, radius_asec):
    """Single query function for profiling."""
    ra_rad = math.radians(ra_deg)
    dec_rad = math.radians(dec_deg)
    radius_rad = math.radians(radius_asec / 3600)
    
    # HTM search
    trixel_ids = search_htm_ind(cat.index_data, ra_rad, dec_rad, radius_rad)
    
    # Load data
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
    
    # Filter
    D = celestial.sphere_distance_fast(ra_rad, dec_rad, cat_data[:, 0], cat_data[:, 1])
    cat_data = cat_data[D < radius_rad, :]
    
    return len(cat_data)


def main():
    parser = argparse.ArgumentParser(description='Profile consolidated format')
    parser.add_argument('--samples', '-n', type=int, default=100, help='Number of queries (default: 100)')
    parser.add_argument('--box-size', type=float, default=10.0, help='Box size in degrees (default: 10)')
    parser.add_argument('--center-ra', type=float, default=100.0, help='Center RA in degrees (default: 100)')
    parser.add_argument('--center-dec', type=float, default=0.0, help='Center Dec in degrees (default: 0)')
    parser.add_argument('--radius', type=float, default=1.5, help='Search radius in arcsec (default: 1.5)')
    args = parser.parse_args()
    
    setup_s3_env()
    
    print("Setting up consolidated catalog...")
    cat = io_consolidated.ConsolidatedCatalog('s3://catalogs/catsHTM2.1/2MASS.hdf5')
    cat.open()
    
    # Generate points
    points = generate_spatial_box_points(
        args.center_ra, args.center_dec,
        args.box_size, args.box_size,
        args.samples, seed=42
    )
    
    print(f"Running {args.samples} queries...")
    
    # Warm up
    for ra, dec in points[:3]:
        run_query(cat, ra, dec, args.radius)
    
    # Reset for accurate profiling
    total_stars = 0
    
    for ra, dec in points:
        stars = run_query(cat, ra, dec, args.radius)
        total_stars += stars
    
    print(f"Total stars found: {total_stars}")
    cat.close()


if __name__ == "__main__":
    main()
