#!/usr/bin/env python3
"""
Debug the HTM search to find why it returns the wrong trixel.
"""

from app.catsHTM import math
from app.catsHTM import numpy as np
from app.catsHTM import sys
try:
    import hdf5plugin
except ImportError:
    pass

from app.catsHTM import h5py
from app.catsHTM import celestial
# Constants
SON_INDEX = np.arange(2, 6)
POLES_LONG_INDEX = np.arange(6, 11, 2)
POLES_LAT_INDEX = np.arange(7, 12, 2)


def debug_htm_search_cone(
    IndexFile_data,
    Long,
    Lat,
    Radius,
    Ind=None,
    depth=0,
    max_depth=5,
):
    """Instrumented version of htm_search_cone with debug output."""
    indent = "  " * depth
    
    if Ind is None:
        Sons = np.arange(8)
        print(f"{indent}Starting at root, Sons={Sons}")
    else:
        Sons = Ind.astype(int)
        print(f"{indent}Recursing with Sons={Sons}")
    
    if depth > max_depth:
        print(f"{indent}Max depth reached, returning empty")
        return []
    
    ID = []
    Nsons = len(Sons)
    PolesLong = np.zeros((3, Nsons))
    PolesLat = np.zeros((3, Nsons))
    
    for i in range(Nsons):
        PolesLong[:, i] = IndexFile_data[POLES_LONG_INDEX, Sons[i]]
        PolesLat[:, i] = IndexFile_data[POLES_LAT_INDEX, Sons[i]]
    
    print(f"{indent}Pole coords (first 3 sons):")
    for i in range(min(3, Nsons)):
        print(f"{indent}  Son {Sons[i]}: poles_long=[{PolesLong[0,i]:.4f}, {PolesLong[1,i]:.4f}, {PolesLong[2,i]:.4f}], "
              f"poles_lat=[{PolesLat[0,i]:.4f}, {PolesLat[1,i]:.4f}, {PolesLat[2,i]:.4f}]")
    
    Flag = celestial.cone_in_polysphere(
        PolesLong, PolesLat, Long, Lat, Radius
    )
    
    print(f"{indent}Cone intersection flags: {Flag[:Nsons]}")
    
    for i in range(Nsons):
        if Flag[i] == 1:
            son_has_children = IndexFile_data[SON_INDEX, Sons[i]]
            print(f"{indent}Son {Sons[i]} intersects cone")
            print(f"{indent}  Son pointers (rows 2-5): {son_has_children}")
            print(f"{indent}  All NaN? {np.isnan(son_has_children).all()}")
            
            if np.isnan(son_has_children).all():
                print(f"{indent}  -> Leaf node, adding {Sons[i]}")
                ID.append(Sons[i])
            else:
                ChildIndices = son_has_children - 1.0
                print(f"{indent}  -> Has children: {ChildIndices}")
                child_results = debug_htm_search_cone(
                    IndexFile_data, Long, Lat, Radius,
                    Ind=ChildIndices, depth=depth+1, max_depth=max_depth
                )
                ID.extend(child_results)
    
    return ID


def main():
    # Load index
    with h5py.File("/tmp/cosmos_download/Cosmos_htm.hdf5", 'r') as f:
        index_data = np.array(f['Cosmos_HTM'], dtype=np.float32)
    
    # Problematic search point
    ra_deg, dec_deg = 150.125, 2.2108
    radius_asec = 100
    
    ra_rad = math.radians(ra_deg)
    dec_rad = math.radians(dec_deg)
    radius_rad = math.radians(radius_asec / 3600)
    
    print(f"Searching at RA={ra_deg}° ({ra_rad:.6f} rad), Dec={dec_deg}° ({dec_rad:.6f} rad)")
    print(f"Radius: {radius_asec}\" ({radius_rad:.6f} rad)\n")
    
    # Run debug search
    results = debug_htm_search_cone(index_data, ra_rad, dec_rad, radius_rad, max_depth=10)
    
    print(f"\n=== FINAL RESULT: {results} ===")
    
    # Also check what happens at depth 12 (leaf level) for specific trixels
    print(f"\n\nChecking leaf-level data for trixels 266626 and 266627:")
    for tid in [266626, 266627]:
        sons = index_data[SON_INDEX, tid]
        poles_long = index_data[POLES_LONG_INDEX, tid]
        poles_lat = index_data[POLES_LAT_INDEX, tid]
        n_sources = index_data[12, tid]
        
        print(f"\nTrixel {tid}:")
        print(f"  Son pointers: {sons}")
        print(f"  All NaN? {np.isnan(sons).all()} (leaf? {np.isnan(sons).all()})")
        print(f"  Pole longitudes: {poles_long}")
        print(f"  Pole latitudes: {poles_lat}")
        print(f"  Sources (row 12): {n_sources}")
        
        # Check if our point is inside this trixel's polygon
        flag = celestial.cone_in_polysphere(
            poles_long.reshape(3, 1),
            poles_lat.reshape(3, 1),
            ra_rad, dec_rad, radius_rad
        )
        print(f"  Contains search point? {flag[0] == 1}")


if __name__ == "__main__":
    main()
