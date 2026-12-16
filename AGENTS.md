# Agents Guide: catalog-server

**Repository:** [AmpelAstro/catalog-server](https://github.com/AmpelAstro/catalog-server)  
**Domain:** Astronomical catalog querying, HDF5 I/O, S3-backed storage  
**Tech Stack:** Python, FastAPI, h5py, ROS3 VFD, HDF5, NumPy

> **⚠️ SECURITY NOTE:** This document intentionally omits all secret credentials. 
> S3 credentials MUST be loaded from `.env` files which are NEVER committed to version control.
> See `.env.example` for template and `PROFILING_GUIDE.md` for usage instructions.

---

## Repository Overview

This repository implements a service for querying astronomical catalogs stored in HDF5 format, with support for both local filesystem and S3-backed storage via the ROS3 Virtual File Driver (VFD).

### Core Components

| Component | Purpose | Key Files |
|-----------|---------|-----------|
| **CATSHTM2** | Hierarchical Triangular Mesh catalog interface | `app/catsHTM/` |
| **REST API** | FastAPI service for catalog queries | `app/main.py`, `app/catalogs.py` |
| **Middleware** | Error handling, logging, tracing | `app/middleware.py` |
| **Tests** | Unit, integration, S3 tests | `tests/` |
| **Profiling** | Performance analysis tools | `profile_*.py`, `analyze_*.py` |

### Catalog Formats

| Format | Description | Structure |
|--------|-------------|-----------|
| **Legacy** | Original multi-file format | Bundled trixels (100 per file) |
| **Consolidated** | Optimized single-file format | Merged index + data + metadata |

---

## Common Tasks

### 1. Setting Up Development Environment

**Goal:** Configure local development environment with all dependencies.

**Commands:**
```bash
# Clone repository
git clone https://github.com/AmpelAstro/catalog-server.git
cd catalog-server

# Install dependencies with pixi
pixi sync

# Activate environment
pixi shell -e dev

# Verify installation
python -c "import h5py, hdf5plugin, numpy; print('OK')"
```

**Dependencies:**
- Python 3.10+
- h5py (HDF5 support)
- hdf5plugin (ZSTD compression)
- numpy, scipy (numerical computing)
- FastAPI, uvicorn (REST service)
- pytest (testing)
- testcontainers (integration tests)

**Environment File (.env):**
```bash
# Copy template to .env (NEVER commit .env!)
cp .env.example .env

# Edit .env with your credentials:
# AWS_ENDPOINT_URL=https://ampel-s3.zeuthen.desy.de:8443
# AWS_ACCESS_KEY_ID=your_key_here
# AWS_SECRET_ACCESS_KEY=your_secret_here
# AWS_DEFAULT_REGION=us-east-1
# H5ROSS3_PATH_STYLE=1
# H5ROSS3_AUTH_METHOD=ENV_VAR

# Add .env to .gitignore
echo ".env" >> .gitignore
```

**Using .env with pixi:**
```bash
# Load .env for a single command
pixi run -e dev --dotenv .env python your_script.py

# Or source it first
source .env
pixi run -e dev python your_script.py
```

**Environment Variables:**
```bash
# S3 access (production) - LOAD FROM .env FILE
# cp .env.example .env
# Edit .env with your credentials
# source .env  # or: export $(grep -v '^#' .env | xargs)

export AWS_ENDPOINT_URL=https://ampel-s3.zeuthen.desy.de:8443
export H5ROSS3_PATH_STYLE=1
export H5ROSS3_AUTH_METHOD=ENV_VAR

# Local development (VersityGW)
export AWS_ENDPOINT_URL=http://localhost:8080
export H5ROSS3_NO_VERIFY_SSL=1
```

---

### 2. Running the Service Locally

**Goal:** Start the FastAPI service for local testing.

**Commands:**
```bash
# Start service
pixi run -e dev uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Test with curl
curl http://localhost:8000/api/catalogs/list
curl "http://localhost:8000/api/catalogs/search?ra=100&dec=0&radius=10"
```

**Service Endpoints:**
- `GET /api/catalogs/list` - List available catalogs
- `POST /api/catalogs/search` - Cone search query
- `GET /api/health` - Health check

---

### 3. Running Tests

**Goal:** Execute unit and integration tests.

**Directory Structure:**
- `tests/` - Contains **actual pytest tests** (files starting with `test_` or ending with `_test.py`)
- `scripts/` - Contains **verification scripts** (not pytest tests, run manually)

**Commands:**
```bash
# All tests (safe for CI - no S3 connection required)
pixi run -e dev pytest

# Specific test file
pixi run -e dev pytest tests/test_catalogs.py

# S3 URI detection tests (no credentials needed - uses temp files)
pixi run -e dev pytest tests/test_s3_catshtm2.py

# Verbose output
pixi run -e dev pytest -v

# Stop after first failure
pixi run -e dev pytest -x

# Only run marked tests
pixi run -e dev pytest -m slow
```

**Test Categories:**
- **Unit tests**: Fast, no external dependencies (run in CI)
- **Integration tests**: Test component interactions (may require Docker)
- **URI tests**: Test S3 URI detection logic (no credentials needed, uses temp files)
- **Scripts**: Verification scripts in `scripts/` directory (manual execution only)

**Note:** Files in `scripts/` are NOT pytest tests and will not be collected by pytest. They are designed to be run manually with `python scripts/verify_*.py`.

---

### 4. Profiling Performance

**Goal:** Analyze performance characteristics of catalog queries.

**Commands:**
```bash
# Realistic workload comparison (legacy vs consolidated)
pixi run -e dev python profile_realistic_workload.py --samples 100

# Consolidated format only with cProfile
pixi run -e dev python -m cProfile -o profile.prof profile_consolidated_only.py

# Analyze cProfile results
pixi run -e dev python -m pstats profile.prof

# Trixel access pattern analysis
pixi run -e dev python analyze_trixel_access.py --samples 1000
```

**Common Profiling Scenarios:**

| Scenario | Command | Purpose |
|----------|---------|---------|
| Baseline | `profile_realistic_workload.py -n 100` | Compare formats |
| Deep dive | `cProfile profile_consolidated_only.py` | Find bottlenecks |
| Access patterns | `analyze_trixel_access.py -n 1000` | Understand locality |

**Interpreting Results:**
- **I/O Bound**: >90% time in `h5py._hl.dataset.Dataset.__getitem__` → ROS3 VFD overhead
- **CPU Bound**: Significant time in HTM search or filtering → Algorithm optimization needed
- **High duplicates**: >50% duplicate rate → Application-level caching would help

---

### 5. Converting Catalogs to Consolidated Format

**Goal:** Convert legacy multi-file catalogs to optimized consolidated format.

**Commands:**
```bash
# Convert a single catalog
pixi run -e dev python app/catsHTM/convert_to_consolidated.py \
    --input-dir /path/to/legacy/files \
    --output consolidated.hdf5

# Convert with compression
pixi run -e dev python app/catsHTM/convert_to_consolidated.py \
    --input-dir /path/to/legacy/files \
    --output consolidated.hdf5 \
    --compression zstd \
    --compression-level 5

# Download from S3 and convert
pixi run -e dev python app/catsHTM/convert_to_consolidated.py \
    --input-uri s3://catalogs/catsHTM2/2MASS/ \
    --output 2MASS_consolidated.hdf5
```

**Conversion Options:**
- `--input-dir`: Local directory with legacy files
- `--input-uri`: S3 URI prefix for legacy files
- `--output`: Output consolidated HDF5 file
- `--compression`: zstd, gzip, or lzf (default: zstd)
- `--compression-level`: 1-9 (default: 5)
- `--chunk-shape`: Tuple for chunking (default: (512, 9))

---

### 5.5. Python Import Best Practices

**Goal:** Write clean, portable import statements.

**Do NOT manipulate `sys.path`:**
```python
# WRONG: Fragile, machine-dependent
import sys
sys.path.insert(0, '/Users/jakob/Documents/ZTF/catalog-server/app/catsHTM')
import celestial

# RIGHT: Assume project root is in PYTHONPATH
from app.catsHTM import celestial
```

**Standard imports come first:**
```python
# Standard library
import math
import numpy as np

# Third-party
import h5py

# Local
from app.catsHTM import io_consolidated
from app.catsHTM import script
```

**Note:** When running tests with pytest, the project root is automatically in PYTHONPATH.
If running scripts directly, use `pixi run -e dev python script.py` or ensure PYTHONPATH includes the project root.

---

### 6. Working with S3 Directly

**Goal:** Access and manipulate catalogs stored in S3.

**Commands:**
```bash
# List files in S3 bucket
pixi run -e dev --dotenv .env python -c "
import boto3
from botocore.client import Config
import os
client = boto3.client('s3', 
    endpoint_url=os.environ['AWS_ENDPOINT_URL'],
    aws_access_key_id=os.environ.get('AWS_ACCESS_KEY_ID'),
    aws_secret_access_key=os.environ.get('AWS_SECRET_ACCESS_KEY'),
    config=Config(signature_version='s3v4'))
for obj in client.list_objects(Bucket='catalogs', Prefix='catsHTM2/2MASS/')['Contents']:
    print(obj['Key'])
"

# Download a file (credentials from .env)
pixi run -e dev --dotenv .env python -c "
import h5py
import os
os.environ.update({
    'AWS_ENDPOINT_URL': os.environ.get('AWS_ENDPOINT_URL', 'https://ampel-s3.zeuthen.desy.de:8443'),
    'H5ROSS3_PATH_STYLE': '1',
    'H5ROSS3_AUTH_METHOD': 'ENV_VAR'
})
with h5py.File('s3://catalogs/catsHTM2.1/2MASS.hdf5', 'r', driver='ros3') as f:
    print(list(f.keys()))
"
```

**S3 Catalog Locations:**
- Legacy: `s3://catalogs/catsHTM2/{CATALOG}/`
- Consolidated: `s3://catalogs/catsHTM2.1/{CATALOG}.hdf5`

Available catalogs: 2MASS, GAIADR2, Cosmos

---

### 7. Debugging ROS3 VFD Issues

**Goal:** Diagnose and fix problems with S3-backed HDF5 access.

**Commands:**
```bash
# Enable debug logging
export HDF5_ROS3_VFD_DEBUG=1
pixi run -e dev python your_script.py

# Test basic connectivity
pixi run -e dev python -c "
import h5py
import os
os.environ['HDF5_ROS3_VFD_DEBUG'] = '1'
with h5py.File('s3://catalogs/catsHTM2.1/2MASS.hdf5', 'r', driver='ros3') as f:
    print('Success:', list(f.keys()))
"

# Check environment variables
env | grep -E "(AWS|H5ROSS3)"
```

**Common Issues & Fixes:**

| Symptom | Likely Cause | Solution |
|---------|--------------|----------|
| `Unable to synchronize access` | Missing/invalid credentials | Check AWS_* environment variables |
| Hang on file open | Network issue or invalid endpoint | Verify endpoint URL, check firewall |
| `ValueError: Unknown driver` | driver='ros3' not specified | Add `driver='ros3'` to h5py.File() |
| `KeyError: dataset` | Wrong dataset name | Check file structure with `list(f.keys())` |
| Slow performance | No caching | Implement application-level cache |

---

### 8. Building and Running with Docker

**Goal:** Package the service in a container for deployment.

**Commands:**
```bash
# Build image
docker build -t catalog-server .

# Run container (mount .env file for credentials)
docker run -p 8000:8000 \
    --env-file .env \
    -e AWS_ENDPOINT_URL=https://ampel-s3.zeuthen.desy.de:8443 \
    -e H5ROSS3_PATH_STYLE=1 \
    catalog-server

# With local S3 (VersityGW)
docker compose up -d versity-gw
```

**Docker Notes:**
- Image includes all Python dependencies
- ROS3 VFD requires h5py compiled with HDF5 ROS3 support
- Mount local catalogs with `-v /path/to/catalogs:/data/catalogs`

---

### 9. Code Quality Checks

**Goal:** Ensure code meets quality standards before committing.

**Commands:**
```bash
# Type checking with pyright
pixi run -e dev pyright

# Formatting with ruff
pixi run -e dev ruff check .
pixi run -e dev ruff format .

# Linting
pixi run -e dev pylint app/

# All checks
pixi run -e dev pre-commit run --all-files
```

**Quality Standards:**
- **Type hints**: All public functions should have type annotations
- **Docstrings**: All modules, classes, and public functions
- **Imports**: Grouped (stdlib, third-party, local), alphabetical
- **Line length**: Maximum 100 characters
- **Encoding**: UTF-8 throughout

---

### 10. Monitoring and Logging

**Goal:** Monitor service health and debug issues in production.

**Commands:**
```bash
# View logs
pixi run -e dev uvicorn app.main:app --log-level debug

# Structured logging
pixi run -e dev python -c "
import structlog
logger = structlog.get_logger()
logger.info('Test message', param=123)
"

# Prometheus metrics (if enabled)
curl http://localhost:8000/metrics
```

**Logging Configuration:**
- Log levels: DEBUG, INFO, WARNING, ERROR, CRITICAL
- Structured logging with `structlog`
- JSON formatting for production
- Console formatting for development

---

## Architecture Decisions

### Why Consolidated Format?

| Factor | Legacy | Consolidated | Decision |
|--------|--------|--------------|----------|
| File count | Many (100s-1000s) | One | ✅ Fewer files = simpler management |
| I/O efficiency | Poor (many file opens) | Good (one file handle) | ✅ 2-3× faster for repeated queries |
| Space efficiency | Uncompressed | ZSTD compressed | ✅ 56% space savings |
| Cloud-friendly | No chunking | Chunked + compressed | ✅ Better S3 partial reads |
| Backward compat | Required | Nice to have | ⚠️ Migration needed |

**Result:** Consolidated format provides **2-3× speedup** for realistic workloads.

### Why ROS3 VFD?

| Approach | Pros | Cons | Decision |
|----------|------|------|----------|
| ROS3 VFD | Transparent, standard | Slow connection setup | ✅ Works with existing h5py code |
| boto3 + BytesIO | More control | Complex, manual | ❌ Too invasive |
| Custom S3 client | Optimal | Maintenance burden | ❌ Reinvent wheel |

**Result:** ROS3 VFD is the **standard approach** for HDF5 + S3 integration.

### Known Limitations

1. **ROS3 VFD Performance**: Each file open incurs ~900ms overhead on local network
2. **No Connection Pooling**: ROS3 doesn't maintain persistent connections efficiently
3. **Chunk Misalignment**: Current consolidated files have poor chunk alignment (only 3.5% single-chunk reads)
4. **Recursive HTM Search**: Python recursion adds overhead to HTM index traversal

### Future Optimizations

| Optimization | Effort | Impact | Priority |
|--------------|--------|--------|----------|
| Application-level cache | Medium | High (64% duplicates) | ⭐⭐⭐⭐ |
| Repacked files (aligned chunks) | High | Medium (reduce I/O 8×) | ⭐⭐⭐ |
| Async I/O | High | Medium | ⭐⭐ |
| Cython for HTM search | Medium | Low | ⭐ |
| Local caching proxy | Medium | High | ⭐⭐⭐⭐ |
| PostgreSQL backend | Very High | Very High | ⭐⭐⭐ |

---

## Getting Help

### Internal Resources

- **Documentation**: Check `README.md`, `PROFILING_GUIDE.md`, `IMPLEMENTATION_PLAN_*.md`
- **Code Comments**: Well-documented modules with docstrings
- **Type Hints**: Most functions have complete type annotations
- **Previous Conversations**: Check Git history and commit messages

### External Resources

- **h5py Documentation**: https://docs.h5py.org/
- **ROS3 VFD Docs**: Part of HDF5 documentation
- **HDF5 Plugin**: https://github.com/HDFGroup/hdf5plugin
- **FastAPI**: https://fastapi.tiangolo.com/
- **Pixi**: https://pixi.sh/

---

## Common Pitfalls

### 1. Import Order Matters

```python
# WRONG: hdf5plugin must be imported BEFORE h5py
import h5py
import hdf5plugin  # Too late! ZSTD won't work

# RIGHT
import hdf5plugin  # First!
import h5py
```

### 2. ROS3 Driver Specification

```python
# WRONG: Will try to use default driver
with h5py.File('s3://bucket/file.hdf5', 'r') as f:
    # May fail or be slow

# RIGHT: Explicitly specify ros3 driver
with h5py.File('s3://bucket/file.hdf5', 'r', driver='ros3') as f:
    # Correct
```

### 3. Environment Variable Scope

```python
# WRONG: Environment variables must be set BEFORE importing h5py
import h5py  # ROS3 VFD already initialized
os.environ['AWS_ENDPOINT_URL'] = '...'  # Too late!

# RIGHT: Set before any h5py operations
os.environ['AWS_ENDPOINT_URL'] = '...'
os.environ['H5ROSS3_PATH_STYLE'] = '1'
import h5py
```

### 4. Credentials Security

```python
# WRONG: Hardcoded credentials
aws_key = 'AKIA...'
aws_secret = 'SECRET...'

# RIGHT: Use environment variables or .env file
import os
os.environ['AWS_ACCESS_KEY_ID'] = '...'

# BEST: Use .env file with --dotenv
pixi run -e dev --dotenv .env python script.py
```

### 5. File Handle Leaks

```python
# WRONG: File never closed
f = h5py.File(uri, 'r', driver='ros3')
data = f['dataset'][:]
# File remains open!

# RIGHT: Use context manager
with h5py.File(uri, 'r', driver='ros3') as f:
    data = f['dataset'][:]
# File automatically closed
```

---

## Summary Cheat Sheet

| Task | Command |
|------|---------|
| Dev environment | `pixi sync && pixi shell -e dev` |
| Run service | `pixi run -e dev uvicorn app.main:app --reload` |
| Run tests | `pixi run -e dev pytest` |
| Profile | `pixi run -e dev python profile_realistic_workload.py` |
| Convert catalog | `pixi run -e dev python convert_to_consolidated.py` |
| Type check | `pixi run -e dev pyright` |
| Format code | `pixi run -e dev ruff format .` |

---

*Last Updated: 2026-11-24*
