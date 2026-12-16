# S3 Connection Guide for CATSHTM2 Catalogs

## Overview

This document describes how to connect to the DESY S3 storage service to access CATSHTM2 catalogs, including both legacy and consolidated formats.

## Prerequisites

### Credentials

Access to the DESY S3 endpoint requires credentials. Obtain these from your administrator.

### Environment Variables

Create a `.env` file in your repository root with the following variables:

```bash
# S3 Bucket and Endpoint
CATSHTM_S3_BUCKET=catalogs
CATSHTM_S3_ENDPOINT=https://ampel-s3.zeuthen.desy.de:8443

# AWS-Compatible Credentials
CATSHTM_S3_ACCESS_KEY=<your-access-key>
CATSHTM_S3_SECRET_KEY=<your-secret-key>
CATSHTM_S3_REGION=us-east-1
```

**IMPORTANT:** Never commit `.env` files to version control. The `.gitignore` already excludes `.env`.

## Automatic Loading

The test suite uses `pytest-dotenv` to automatically load variables from `.env` files. For standalone Python scripts, manually load them:

```python
from dotenv import load_dotenv
load_dotenv('/path/to/repository/.env')
```

## ROS3 VFD Configuration

For reading HDF5 files directly from S3 using h5py's ROS3 Virtual File Driver (VFD), set these environment variables:

```python
import os

os.environ["AWS_ENDPOINT_URL"] = os.environ["CATSHTM_S3_ENDPOINT"]
os.environ["AWS_ACCESS_KEY_ID"] = os.environ["CATSHTM_S3_ACCESS_KEY"]
os.environ["AWS_SECRET_ACCESS_KEY"] = os.environ["CATSHTM_S3_SECRET_KEY"]
os.environ["AWS_DEFAULT_REGION"] = os.environ["CATSHTM_S3_REGION"]
os.environ["H5ROSS3_PATH_STYLE"] = "1"  # Force path-style URLs
os.environ["H5ROSS3_AUTH_METHOD"] = "ENV_VAR"  # Use environment variables
```

## Important Notes

### Plugin Order

When using compressed HDF5 files (like consolidated format with ZSTD):

1. **Import `hdf5plugin` BEFORE `h5py`**
2. This ensures the ZSTD filter is registered before h5py initializes

```python
# CORRECT order
import hdf5plugin  # Register compression plugins first
import h5py        # Then import h5py

# Now you can read ZSTD-compressed HDF5 files from S3
with h5py.File(s3_url, 'r', driver='ros3') as f:
    data = f['dataset'][:]
```

### S3 URIs

Construct S3 URIs using the format: `s3://BUCKET/PATH/TO/FILE`

#### Legacy Format
- Base: `s3://{bucket}/catsHTM2/{catalog}/{catalog}_htm.hdf5`
- Example (2MASS): `s3://catalogs/catsHTM2/2MASS/TMASS_htm.hdf5`
- Dataset name: `{catalog}_HTM` (e.g., `TMASS_HTM`)

#### Consolidated Format
- Base: `s3://{bucket}/catsHTM2.1/{catalog}.hdf5`
- Example (2MASS): `s3://catalogs/catsHTM2.1/2MASS.hdf5`
- Dataset name: `index`

### Available Catalogs

| Catalog | Legacy Path | Consolidated Path |
|---------|-------------|-------------------|
| 2MASS | `catsHTM2/2MASS/TMASS_htm.hdf5` | `catsHTM2.1/2MASS.hdf5` |
| Cosmos | `catsHTM2/Cosmos/Cosmos_htm.hdf5` | `catsHTM2.1/Cosmos.hdf5` |
| GAIA DR2 | `catsHTM2/GAIA/DR2/GAIADR2_htm.hdf5` | TBD |

## Troubleshooting

### Error: "Unable to synchronously open file"

**Cause:** Missing or incorrect credentials, endpoint, or region.

**Solution:**
1. Verify `.env` file contains all required variables
2. Check that credentials are correct
3. Ensure `CATSHTM_S3_ENDPOINT` is set to `https://ampel-s3.zeuthen.desy.de:8443`

### Error: "Can't synchronously read data (can't find plugin)"

**Cause:** hdf5plugin not imported before h5py, or missing from environment.

**Solution:**
1. Install hdf5plugin: `pip install hdf5plugin`
2. Import hdf5plugin BEFORE h5py in your code
3. For pixi environments, add hdf5plugin to your dependencies

### Error: "Response missing required ETag header"

**Cause:** S3 endpoint not returning proper headers for ROS3 VFD.

**Solution:**
1. Ensure all environment variables are set correctly
2. Try restarting your Python interpreter
3. Check network connectivity to the DESY endpoint

## Working Example

See `tests/test_2mass_htm_parity.py` for a complete working example that:
1. Loads credentials from `.env`
2. Configures ROS3 VFD
3. Reads both legacy and consolidated index files from S3
4. Compares HTM trixel selection results

## References

- [HDF Group ROS3 Documentation](https://portal.hdfgroup.org/display/support/HDF5+and+Amazon+S3)
- [hdf5plugin GitHub](https://github.com/DesyDM/hdf5plugin)
- [pytest-dotenv](https://pypi.org/project/pytest-dotenv/)
