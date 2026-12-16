#!/usr/bin/env python3
"""
Direct comparison test between legacy and consolidated HTM search implementations.
"""

from app.catsHTM import math
from app.catsHTM import numpy as np
from app.catsHTM import sys
try:
    import hdf5plugin
except ImportError:
    pass

from app.catsHTM import h5py
# Import functions
from app.catsHTM import celestial
# Define constants (must match script.py)
SON_INDEX = np.arange(2, 6)
POLES_LONG_INDEX = np.arange(6, 11, 2)
POLES_LAT_INDEX = np.arange(7, 12, 2)


def legacy_htm_search_cone(
    IndexFile_data,
    Long,
    Lat,
    Radius,
    Ind=None,
):
    """Original htm_search_cone from script.py"""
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
    
    Flag = celestial.cone_in_polysphere(
        PolesLong, PolesLat, Long, Lat, Radius
    )
    
    for i in range(Nsons):
        if Flag[i] == 1:
            son_has_children = IndexFile_data[SON_INDEX, Sons[i]]
            if np.isnan(son_has_children).all():
                ID.append(Sons[i])
            else:
                ChildIndices = son_has_children - 1.0
                ID.extend(legacy_htm_search_cone(
                    IndexFile_data, Long, Lat, Radius, Ind=ChildIndices
                ))
    
    return ID


def legacy_search_htm_ind(IndexFile_data, Long, Lat, Radius):
    """Original search_htm_ind from script.py"""
    ID = legacy_htm_search_cone(IndexFile_data, Long, Lat, Radius)
    ID_array = np.array(ID)
    ID_w_sources = ID_array[IndexFile_data[12, ID_array] > 0]
    return ID_w_sources


# Import consolidated ht m_search_cone
from cone_search_consolidated import htm_search_cone as consolid_htm_search_cone


def consolid_search_htm_ind(IndexFile_data, Long, Lat, Radius):
    """Wrapper matching legacy search_htm_ind"""
    ID = consolid_htm_search_cone(IndexFile_data, Long, Lat, Radius)
    ID_array = np.array(ID)
    ID_w_sources = ID_array[IndexFile_data[12, ID_array] > 0]
    return ID_w_sources


def test_parity():
    """Compare legacy and consolidated HTM search on the same index data."""
    
    # Load the index
    with h5py.File("/tmp/cosmos_download/Cosmos_htm.hdf5", 'r') as f:
        index_data = np.array(f['Cosmos_HTM'], dtype=np.float32)
    
    print(f"Index shape: {index_data.shape}")
    
    # Test points
    test_points = [
        (150.125, 2.2108, 100),      # Problematic point
        (150.5555, 2.2232, 10),       # Known working point from earlier test
        (149.6298, 2.6416, 50),       # Another known working point
        (150.2718, 2.3747, 100),      # Yet another known working point
    ]
    
    for ra_deg, dec_deg, radius_asec in test_points:
        ra_rad = math.radians(ra_deg)
        dec_rad = math.radians(dec_deg)
        radius_rad = math.radians(radius_asec / 3600)
        
        print(f"\n--- Testing ({ra_deg}°, {dec_deg}°), r={radius_asec}\" ---")
        
        # Legacy search
        legacy_ids = legacy_search_htm_ind(index_data, ra_rad, dec_rad, radius_rad)
        print(f"Legacy: {legacy_ids}")
        
        # Consolidated search
        consolid_ids = consolid_search_htm_ind(index_data, ra_rad, dec_rad, radius_rad)
        print(f"Consolidated: {consolid_ids}")
        
        # Compare
        if np.array_equal(np.sort(legacy_ids), np.sort(consolid_ids)):
            print("✓ MATCH")
        else:
            print("✗ MISMATCH!")
            return False
    
    return True


if __name__ == "__main__":
    success = test_parity()
    sys.exit(0 if success else 1)
