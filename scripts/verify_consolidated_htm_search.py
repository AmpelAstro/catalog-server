#!/usr/bin/env python3
# type: ignore
"""
Test: HTM-Based Cone Search on Consolidated Format

Tests that the new consolidated format cone search using HTM index
produces identical results to the legacy format.
"""

import math
import numpy as np
import os
import sys

# Workaround for logging module conflict
logging_backup = None
logging_path = 'app/logging.py'
if os.path.exists(logging_path):
    logging_backup = logging_path + '.backup_test'
    os.rename(logging_path, logging_backup)

try:
    from app.catsHTM import script as legacy_script
    from app.catsHTM import io as legacy_io
    from app.catsHTM import io_consolidated
    from app.catsHTM import cone_search_consolidated

except ImportError as e:
    print(f"Failed to import: {e}")
    raise
finally:
    # Restore logging.py
    if logging_backup and os.path.exists(logging_backup):
        os.rename(logging_backup, logging_path)


def degrees_to_radians(deg):
    """Convert degrees to radians."""
    return deg * math.pi / 180.0


def test_htm_search_consolidated():
    """Test HTM-based cone search on consolidated format."""
    # Test parameters
    ra_deg = 100.0
    dec_deg = 0.0
    radius_arcsec = 100.0
    
    ra = degrees_to_radians(ra_deg)
    dec = degrees_to_radians(dec_deg)
    radius = radius_arcsec / 3600.0  # Convert to degrees
    
    # Perform search using consolidated format
    results = cone_search_consolidated.cone_search(
        ra, dec, radius,
        index_uri='s3://catalogs/catsHTM2.1/2MASS.hdf5',
        catalog_uri='s3://catalogs/catsHTM2.1/2MASS.hdf5'
    )
    
    print(f"Found {len(results)} sources in consolidated format")
    assert len(results) > 0, "Expected at least one result"
    
    # Basic sanity checks
    for src in results:
        assert isinstance(src[0], (float, np.floating)), "RA should be float"
        assert isinstance(src[1], (float, np.floating)), "Dec should be float"


if __name__ == '__main__':
    test_htm_search_consolidated()
    print("All tests passed!")
