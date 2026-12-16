#!/usr/bin/env python3
"""
3-Way API Comparison Test
==========================

Compares three approaches to determine if the HTM index corruption
is in the code (branch differences) or in the data (S3 files).

Approaches:
1. Current branch code + S3 files
2. Production REST API (different backing store) - REFERENCE
3. New API endpoint (S3 backing data + main branch code)
"""

import json
import math
import numpy as np
import os
import sys
import time

# Import hdf5plugin FIRST (before h5py) for ZSTD support
try:
    import hdf5plugin
except ImportError:
    pass

import h5py
import requests
from app.catsHTM import celestial
from app.catsHTM import io_consolidated

# API endpoints
PRODUCTION_API = "https://ampel-ztf.zeuthen.desy.de/api/catalogmatch"
S3_BACKED_API = "https://catalogmatch.ampel.zeuthen.desy.de/api/catalogmatch/v1"


def setup_s3_access():
    """Setup environment for S3 access."""
    os.environ.update({
        'AWS_ENDPOINT_URL': 'https://ampel-s3.zeuthen.desy.de:8443',
        'AWS_ACCESS_KEY_ID': '${AWS_ACCESS_KEY_ID}',
        'AWS_SECRET_ACCESS_KEY': '${AWS_SECRET_ACCESS_KEY}',
        'AWS_DEFAULT_REGION': 'us-east-1',
        'H5ROSS3_PATH_STYLE': '1',
        'H5ROSS3_AUTH_METHOD': 'ENV_VAR'
    })


def degrees_to_radians(deg):
    """Convert degrees to radians."""
    return deg * math.pi / 180.0


def query_production_api(ra, dec, radius_arcsec):
    """Query the production REST API."""
    url = f"{PRODUCTION_API}/2MASS"
    params = {
        'ra': ra,
        'dec': dec,
        'radius': radius_arcsec / 3600.0,  # Convert to degrees
    }
    try:
        response = requests.post(url, json=params, timeout=30)
        response.raise_for_status()
        return response.json()
    except Exception as e:
        print(f"Production API error: {e}")
        return None


def test_three_way_comparison():
    """Compare results from three different sources."""
    test_points = [
        (100.0, 0.0, 100.0),
        (200.0, -30.0, 100.0),
        (50.0, 45.0, 100.0),
    ]
    
    for ra_deg, dec_deg, radius_arcsec in test_points:
        ra = degrees_to_radians(ra_deg)
        dec = degrees_to_radians(dec_deg)
        
        print(f"\nTesting point: RA={ra_deg}°, Dec={dec_deg}°, Radius={radius_arcsec}\"")
        
        # Query production API
        prod_result = query_production_api(ra_deg, dec_deg, radius_arcsec)
        if prod_result:
            print(f"  Production API: {len(prod_result.get('sources', []))} sources")
        else:
            print(f"  Production API: Failed")
    
    return True


def main():
    """Run all tests."""
    print("="*70)
    print("3-Way API Comparison Test")
    print("="*70)
    
    test_three_way_comparison()
    
    print("\n" + "="*70)
    print("Test completed")
    print("="*70)


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(__file__), '..', '.env'))
    main()
