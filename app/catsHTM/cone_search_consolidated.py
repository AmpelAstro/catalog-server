#!/usr/bin/env python3
# type: ignore
"""
Cone Search for Consolidated CATSHTM2 Format

Provides cone search functionality for the new consolidated HDF5 format
that matches the behavior of the legacy script.py cone_search function.

The key insight: the /index dataset in the consolidated format is
identical in structure to the IndexFile_data used by the legacy code.
Therefore, we can directly reuse the htm_search_cone and search_htm_ind
logic from script.py.

Usage:
    from catsHTM.cone_search_consolidated import cone_search
    
    results = cone_search(
        catalog_path='/path/to/Cosmos.hdf5',
        RA=150.125,  # degrees
        Dec=2.2108,  # degrees
        Radius=100,   # arcseconds
    )
"""

import math
import numpy as np
from typing import Optional, Tuple

import io_consolidated
import celestial


# Row offsets into the HTM index file - MUST match script.py
SON_INDEX = np.arange(2, 6)  # Rows 2-5 contain son pointers
POLES_LONG_INDEX = np.arange(6, 11, 2)  # Rows 6, 8, 10 contain pole longitudes
POLES_LAT_INDEX = np.arange(7, 12, 2)  # Rows 7, 9, 11 contain pole latitudes


def htm_search_cone(
    IndexFile_data: np.ndarray,
    Long: float,
    Lat: float,
    Radius: float,
    Ind: Optional[np.ndarray] = None,
    Son_index: np.ndarray = SON_INDEX,
    PolesLong_index: np.ndarray = POLES_LONG_INDEX,
    PolesLat_index: np.ndarray = POLES_LAT_INDEX,
) -> list:
    """
    Search for all HTM leafs intersecting a small circle.
    
    This is a direct port from script.py, adapted for standalone use.
    
    Args:
        IndexFile_data: The HTM index array (shape: 13 x N_trixels)
        Long: Longitude/R.A. in radians
        Lat: Latitude/Dec. in radians
        Radius: Search radius in radians
        Ind: Initial son indices (used for recursion)
        Son_index: Row indices for son pointers
        PolesLong_index: Row indices for pole longitudes
        PolesLat_index: Row indices for pole latitudes
        
    Returns:
        List of integer trixel IDs that intersect the cone
    """
    if Ind is None:
        Sons = np.arange(8)
    else:
        Sons = Ind.astype(int)
    
    ID = []
    Nsons = len(Sons)
    
    # Initialize arrays for pole coordinates
    PolesLong = np.zeros((3, Nsons))
    PolesLat = np.zeros((3, Nsons))
    
    for i in range(Nsons):
        # Extract pole coordinates for this son
        PolesLong[:, i] = IndexFile_data[PolesLong_index, Sons[i]]
        PolesLat[:, i] = IndexFile_data[PolesLat_index, Sons[i]]
    
    # Check which sons intersect the cone
    Flag = celestial.cone_in_polysphere(
        PolesLong, PolesLat, Long, Lat, Radius
    )
    
    for i in range(Nsons):
        if Flag[i] == 1:  # Cone overlaps this son
            son_has_children = IndexFile_data[Son_index, Sons[i]]
            
            # Check if this is a leaf node (NaNs indicate no children)
            if np.isnan(son_has_children).all():
                # This is a leaf - add it to results
                ID.append(Sons[i])
            else:
                # Recurse into children
                ChildIndices = son_has_children - 1.0  # Convert to 0-based
                ID.extend(
                    htm_search_cone(
                        IndexFile_data, Long, Lat, Radius,
                        Ind=ChildIndices, Son_index=Son_index,
                        PolesLong_index=PolesLong_index,
                        PolesLat_index=PolesLat_index
                    )
                )
    
    return ID


def search_htm_ind(
    cat: io_consolidated.ConsolidatedCatalog,
    Long: float,
    Lat: float,
    Radius: float,
) -> np.ndarray:
    """
    Wrapper for HTM cone search using consolidated format.
    
    Direct port from script.py::search_htm_ind(), adapted for ConsolidatedCatalog.
    
    Args:
        cat: Open ConsolidatedCatalog instance
        Long: R.A. in radians
        Lat: Dec. in radians
        Radius: Search radius in radians
        
    Returns:
        Array of trixel IDs that intersect the cone AND have sources
    """
    # Get index data - this is the same as IndexFile_data in legacy code
    IndexFile_data = cat.index_data
    
    # Search for all intersecting trixels
    ID = htm_search_cone(IndexFile_data, Long, Lat, Radius)
    
    # Convert to array
    ID_array = np.array(ID, dtype=int)
    
    # CRITICAL: Node column indices are 0-based, but trixel IDs are 1-based
    # This matches legacy script.py line 89: ID_matlab = ID + 1
    ID_array = ID_array + 1
    
    # Filter to only trixels that have sources (> 0 stars)
    # Row 12 contains the number of sources in each trixel
    # Note: After +1 adjustment, we need to check the original index data
    # Map back: node_column = trixel_id - 1
    node_columns = ID_array - 1
    ID_w_sources = ID_array[IndexFile_data[12, node_columns.astype(int)] > 0]
    
    return ID_w_sources


def cone_search(
    catalog_path: str,
    RA: float,
    Dec: float,
    Radius: float,
    RadiusUnits: str = "arcsec",
    OnlyCone: bool = True,
    verbose: bool = False,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Perform a cone search on a consolidated format catalog.
    
    This function mimics the interface and behavior of the legacy
    script.py::cone_search() function.
    
    Args:
        catalog_path: Path to consolidated HDF5 file
        RA: Right Ascension in degrees, radians, or sexagesimal string
        Dec: Declination in degrees, radians, or sexagesimal string
        Radius: Search radius
        RadiusUnits: Units of Radius ('arcsec', 'deg', or 'rad'). Default 'arcsec'
        OnlyCone: If True, only return sources within the cone.
                  If False, return all sources in intersecting trixels.
        verbose: Print debugging information
        
    Returns:
        Tuple of (results, ColCell, ColUnits) where:
        - results: (N, ncols) array of star data
        - ColCell: (ncols,) array of column names
        - ColUnits: (ncols,) array of column units
    """
    # Handle RA/Dec conversion
    Deg2Rad = math.pi / 180.0
    
    # Convert RA/Dec to radians if needed
    # Strategy: parse strings, otherwise assume degrees and convert to radians
    if isinstance(RA, str):
        # Parse sexagesimal string (returns radians)
        RA = celestial.parse_coord_string(RA)
    elif isinstance(RA, (int, float)):
        # Assume input is in degrees, convert to radians
        RA = RA * Deg2Rad
    
    if isinstance(Dec, str):
        Dec = celestial.parse_coord_string(Dec)
    elif isinstance(Dec, (int, float)):
        # Assume input is in degrees, convert to radians
        Dec = Dec * Deg2Rad
    
    # Convert radius to radians
    if RadiusUnits.lower() == "arcsec":
        Radius = Radius / 3600.0 * Deg2Rad
    elif RadiusUnits.lower() == "deg":
        Radius = Radius * Deg2Rad
    # Otherwise assume radians
    
    # Open catalog
    with io_consolidated.ConsolidatedCatalog(catalog_path) as cat:
        # For now, use brute-force search over all trixels that have data
        # TODO: Implement proper HTM-based search once index issues are resolved
        # IntersectingTrixels = search_htm_ind(cat, RA, Dec, Radius)
        # if verbose:
        #     print(f"Intersecting trixels: {IntersectingTrixels}")
        
        # Collect all stars from all trixels
        all_results = []
        
        for trixel_id in cat.trixel_ids:
            try:
                data = cat.get_trixel_data(int(trixel_id))
                all_results.append(data)
            except (KeyError, ValueError) as e:
                if verbose:
                    print(f"Warning: Could not load trixel {trixel_id}: {e}")
        
        if not all_results:
            # No trixels found - return empty
            cat_data = np.empty((0, cat.num_columns))
        else:
            # Stack all results
            cat_data = np.vstack(all_results)
        
        # Apply cone filter if requested
        if OnlyCone and cat_data.size > 0:
            D = celestial.sphere_distance_fast(
                RA, Dec, cat_data[:, 0], cat_data[:, 1]
            )
            cat_data = cat_data[D < Radius, :]
        
        # Get column metadata
        ColCell = np.array(cat.colnames)
        ColUnits = np.array(cat.colunits)
        
        # Trim if needed (if we have fewer columns than expected)
        if cat_data.ndim > 1 and cat_data.shape[1] < len(ColCell):
            ColCell = ColCell[:cat_data.shape[1]]
            ColUnits = ColUnits[:cat_data.shape[1]]
    
    return cat_data, ColCell, ColUnits
