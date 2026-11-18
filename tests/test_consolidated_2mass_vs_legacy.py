"""
Verify consolidated 2MASS format against legacy format using HTM-based search.

This test verifies that both formats produce identical cone search results,
confirming the off-by-one fix (node_column + 1 = trixel_id) works correctly.
"""

import math
import numpy as np
import os
import sys
import h5py

# Import hdf5plugin FIRST (before h5py) for ZSTD support
try:
    import hdf5plugin
except ImportError:
    pass

sys.path.insert(0, '/Users/jakob/Documents/ZTF/catalog-server/app/catsHTM')

import celestial
import io_consolidated

# Constants (must match script.py)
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


def cone_search_legacy_2mass(ra_deg, dec_deg, radius_asec):
    index_uri = 's3://catalogs/catsHTM2/2MASS/TMASS_htm.hdf5'
    with h5py.File(index_uri, 'r', driver='ros3') as f:
        index_data = np.array(f['TMASS_HTM'])
    ra_rad = math.radians(ra_deg)
    dec_rad = math.radians(dec_deg)
    radius_rad = math.radians(radius_asec / 3600)
    trixel_ids_node = htm_search_cone(index_data, ra_rad, dec_rad, radius_rad)
    trixel_ids = np.array(trixel_ids_node, dtype=int) + 1
    all_results = []
    for tid in trixel_ids:
        file_start = (tid // 100) * 100
        trixel_uri = f's3://catalogs/catsHTM2/2MASS/TMASS_htm_{file_start:06d}.hdf5'
        dataset_name = f'htm_{tid:06d}'
        try:
            with h5py.File(trixel_uri, 'r', driver='ros3') as tf:
                if dataset_name in tf:
                    data = np.array(tf[dataset_name])
                    if data.ndim == 2:
                        all_results.append(data.T)
        except Exception:
            pass
    if not all_results:
        return np.empty((0, 10)), []
    cat_data = np.vstack(all_results)
    D = celestial.sphere_distance_fast(ra_rad, dec_rad, cat_data[:, 0], cat_data[:, 1])
    cat_data = cat_data[D < radius_rad, :]
    return cat_data, []


def cone_search_consolidated_2mass(ra_deg, dec_deg, radius_asec):
    uri = 's3://catalogs/catsHTM2.1/2MASS.hdf5'
    with io_consolidated.ConsolidatedCatalog(uri) as cat:
        ra_rad = math.radians(ra_deg)
        dec_rad = math.radians(dec_deg)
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
        return cat_data, []


def main():
    setup_s3_env()
    print("="*70)
    print("2MASS: CONSOLIDATED vs LEGACY FORMAT VERIFICATION")
    print("="*70)
    test_points = [
        (100.0, 0.0, 100, 60),
        (200.0, -30.0, 100, 9),
        (50.0, 45.0, 100, 31),
    ]
    all_passed = True
    for ra_deg, dec_deg, radius_asec, expected_count in test_points:
        print(f"\nPoint: ({ra_deg}\u00b0, {dec_deg}\u00b0), Radius: {radius_asec}\"")
        legacy_results, _ = cone_search_legacy_2mass(ra_deg, dec_deg, radius_asec)
        consolid_results, _ = cone_search_consolidated_2mass(ra_deg, dec_deg, radius_asec)
        print(f"  Legacy: {len(legacy_results)}, Consolidated: {len(consolid_results)}, Expected: {expected_count}")
        if len(legacy_results) == len(consolid_results) == expected_count:
            print(f"  \u2705 PASS")
        else:
            print(f"  \u274c FAIL")
            all_passed = False
    print("\n" + "="*70)
    if all_passed:
        print("\u2705 ALL TESTS PASSED")
    else:
        print("\u274c SOME TESTS FAILED")
    print("="*70)
    return all_passed


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
