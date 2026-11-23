# Profiling Guide: CATSHTM2 S3 Storage

**Last Updated:** 2026-11-23  
**Target:** DESY S3 endpoint (ampel-s3.zeuthen.desy.de:8443)  
**Project Manager:** [Pixi](https://pixi.sh/) - Modern Python package and environment management

> **💡 Tip:** All commands in this guide can be executed with `pixi run -e dev` prefix.
> Example: `pixi run -e dev python profile_realistic_workload.py`

---

## Quick Start

### Using Pixi (Recommended)

This project uses **[Pixi](https://pixi.sh/)** for environment management. Pixi automatically manages Python environments and dependencies.

```bash
# Install pixi (if not already installed)
curl -fsSL https://pixi.sh/install.sh | bash

# Activate the dev environment and run scripts
pixi run -e dev python profile_realistic_workload.py --samples 100
pixi run -e dev python analyze_trixel_access.py --samples 1000
pixi run -e dev python -m cProfile -o profile.prof profile_consolidated_only.py
```

Pixi automatically installs all dependencies (h5py, hdf5plugin, numpy, etc.) and activates the virtual environment.

### Manual Execution

Alternatively, you can activate the pixi environment manually and run scripts:

```bash
# Activate the environment
pixi shell -e dev

# Then run scripts normally
python profile_realistic_workload.py --samples 100
# Exit the shell when done
exit
```

### Prerequisites

Ensure the following environment variables are set:

```bash
# Required for ROS3 VFD authentication
export AWS_ENDPOINT_URL=https://ampel-s3.zeuthen.desy.de:8443
export AWS_ACCESS_KEY_ID=catalog-writer
export AWS_SECRET_ACCESS_KEY=98BvJQog/sC3jDNC8wQTSInQontUIU0J8m/d4k5K
export AWS_DEFAULT_REGION=us-east-1

# Required for ROS3 VFD configuration
export H5ROSS3_PATH_STYLE=1           # Force path-style URLs
export H5ROSS3_AUTH_METHOD=ENV_VAR    # Use env vars for auth
export H5ROSS3_USE_SSL=true            # Use HTTPS (default)
```

**Important:** These credentials are for **read-only access** to public catalogs.
Do not commit them to version control.

**Best Practice:** Store credentials in a `.env` file and load with `python-dotenv`:

```bash
# Create .env file (add to .gitignore!)
echo "AWS_ENDPOINT_URL=https://ampel-s3.zeuthen.desy.de:8443" >> .env
echo "AWS_ACCESS_KEY_ID=catalog-writer" >> .env
echo "AWS_SECRET_ACCESS_KEY=98BvJQog/sC3jDNC8wQTSInQontUIU0J8m/d4k5K" >> .env
echo "AWS_DEFAULT_REGION=us-east-1" >> .env
echo "H5ROSS3_PATH_STYLE=1" >> .env
echo "H5ROSS3_AUTH_METHOD=ENV_VAR" >> .env

# Tell pixi to load .env automatically
pixi run -e dev --dotenv .env python your_script.py

# Or use pytest-dotenv for tests
pixi run -e dev pytest --dotenv=.env
```

---

## Available Catalogs

### Legacy Format (Multi-file)

| Catalog | Index File | Trixel Files Pattern |
|---------|------------|---------------------|
| 2MASS | `s3://catalogs/catsHTM2/2MASS/TMASS_htm.hdf5` | `s3://catalogs/catsHTM2/2MASS/TMASS_htm_NNNN00.hdf5` |
| GAIA DR2 | `s3://catalogs/catsHTM2/GAIA/DR2/GAIADR2_htm.hdf5` | `s3://catalogs/catsHTM2/GAIA/DR2/GAIADR2_htm_NNNN00.hdf5` |
| Cosmos | `s3://catalogs/catsHTM2/COSMOS/COSMOS_htm.hdf5` | `s3://catalogs/catsHTM2/COSMOS/COSMOS_htm_NNNN00.hdf5` |

**Note:** Trixel files are bundled in groups of 100. Dataset `NNNNNN` is stored in file `NNNN00.hdf5`.

### Consolidated Format (Single-file)

| Catalog | File | Dataset Names |
|---------|------|---------------|
| 2MASS | `s3://catalogs/catsHTM2.1/2MASS.hdf5` | `catalog`, `index`, `trixel_ids`, `trixel_offsets` |
| GAIA DR2 | `s3://catalogs/catsHTM2.1/GAIADR2.hdf5` | Same as above |
| Cosmos | `s3://catalogs/catsHTM2.1/Cosmos.hdf5` | Same as above |

**Note:** Consolidated files require `hdf5plugin` import before `h5py` for ZSTD decompression.

---

## Profiling Scripts

### 1. `profile_realistic_workload.py`

Compares Legacy vs Consolidated format performance for realistic workloads.

**Usage:**
```bash
# Run with default settings (100 samples, 10x10 deg box, 1.5" radius)
python profile_realistic_workload.py

# Custom configuration
python profile_realistic_workload.py \
    --samples 1000 \
    --box-size 5.0 \
    --center-ra 200.0 \
    --center-dec -30.0 \
    --radius 10.0
```

**Options:**
- `--samples, -n`: Number of queries (default: 100)
- `--box-size`: Side length of square box in degrees (default: 10.0)
- `--center-ra`: Center Right Ascension in degrees (default: 100.0)
- `--center-dec`: Center Declination in degrees (default: 0.0)
- `--radius`: Cone search radius in arcseconds (default: 1.5)

**What it measures:**
- Total time per format
- Time breakdown: HTM search, I/O, filtering
- Files opened, data transferred
- Per-query statistics

---

### 2. `profile_consolidated_only.py`

Lightweight profiler for consolidated format only. Designed for use with `cProfile`.

**Usage:**
```bash
# Normal run
python profile_consolidated_only.py --samples 100

# With cProfile for detailed analysis
python -m cProfile -o profile_consolidated.prof -s cumulative profile_consolidated_only.py --samples 100

# View cProfile results
python -m pstats profile_consolidated.prof
```

**cProfile Sorting Options:**
- `-s cumulative`: Sort by cumulative time (shows total time including sub-calls)
- `-s tottime`: Sort by exclusive time (shows time excluding sub-calls)
- `-s calls`: Sort by number of calls
- `-s ncalls`: Sort by cumulative number of calls

---

### 3. `analyze_trixel_access.py`

Analyzes trixel access patterns to understand spatial locality and duplication.

**Usage:**
```bash
# Analyze access patterns
python analyze_trixel_access.py --samples 1000
```

**What it tracks:**
- Total and unique trixel accesses
- Duplicate rate (% of accesses that are repeats)
- Trixels per query distribution
- Spatial clustering of accessed trixels
- Most frequently accessed trixels
- Gap histograms between consecutive trixels

**Example Output:**
```
Basic Statistics:
  Total trixel accesses: 1000
  Unique trixels touched: 363
  Duplicate rate: 63.8%
  Average trixels per query: 1.00
```

---

## Environment Management with Pixi

### Creating the Environment

The project already includes a `pixi.toml` file with all required dependencies:

```toml
[pixi.project]
channels = ["conda-forge"]
platforms = ["linux-64", "osx-arm64"]

[environments.dev.dependencies]
h5py = ">=3.0"
hdf5plugin = ">=4.0"
numpy = ">=1.24"
scipy = ">=1.10"
pandas = ">=2.0"
tqdm = ">=4.60"
pytest = ">=7.0"
pydantic = ">=2.0"
structlog = ">=23.0"
requests = ">=2.30"
python-dotenv = ">=1.0"
testcontainers = ">=4.0"
```

### Adding Dependencies

To add a new package:

```bash
pixi add PACKAGE_NAME
# or specify version
pixi add PACKAGE_NAME>=VERSION
```

### Listing Environments

```bash
pixi list
```

### Activating Environment

```bash
# Temporary activation (runs command in environment)
pixi run -e dev COMMAND

# Permanent activation (enters shell)
pixi shell -e dev
```

### Updating Dependencies

```bash
pixi update
```

---

## Common Issues & Solutions

### Issue: Import Errors

**Problem:** `ModuleNotFoundError: No module named 'hdf5plugin'`

**Solution:** Ensure `hdf5plugin` is installed and imported **before** `h5py`:
```python
import hdf5plugin  # MUST come before h5py!
import h5py
```

Or install it:
```bash
pip install hdf5plugin
# or with pixi:
pixi add hdf5plugin
```

---

### Issue: ROS3 VFD Not Working

**Symptoms:** `ValueError: Unable to synchronize access` or hangs indefinitely.

**Solutions:**

1. Verify environment variables are set:
   ```bash
   env | grep -E "(AWS|H5ROSS3)"
   ```

2. Ensure `driver='ros3'` is specified when opening files:
   ```python
   with h5py.File('s3://bucket/file.hdf5', 'r', driver='ros3') as f:
       # ...
   ```

3. Try with debug logging:
   ```bash
   export HDF5_ROS3_VFD_DEBUG=1
   ```

---

### Issue: Slow Performance

**Expected Behavior:**
- Local network: ~300-900ms per query
- Remote/WAN: Several seconds per query

**Debugging Steps:**

1. Check if you're hitting the cache:
   ```python
   # First run warms the cache
   # Second run should be faster if caching works
   ```

2. Profile with cProfile to identify bottlenecks:
   ```bash
   python -m cProfile -s cumulative your_script.py
   ```

3. Check S3 connectivity:
   ```bash
   curl -v https://ampel-s3.zeuthen.desy.de:8443/
   ```

---

## Best Practices

### 1. Always Import hdf5plugin First

```python
# CORRECT
import hdf5plugin
import h5py

# INCORRECT (may fail to decompress ZSTD)
import h5py
import hdf5plugin
```

### 2. Use Context Managers

Always use `with` statements to ensure files are closed:

```python
with h5py.File(uri, 'r', driver='ros3') as f:
    data = f['dataset'][:]
# File automatically closed here
```

### 3. Warm Up Caches Before Timing

```python
# Warm up
cat = ConsolidatedCatalog(uri)
cat.open()
first_query = cat.get_trixel_data(some_id)  # First access loads index

# NOW start timing
start = time.perf_counter()
# ... your benchmarks ...
```

### 4. Use Consistent Seeds for Reproducibility

```python
rng = np.random.default_rng(seed=42)
points = rng.uniform(...)
```

---

## Understanding Results

### Performance Interpretation

| Component | Expected Time | Notes |
|-----------|---------------|-------|
| HTM Search | < 1ms | Pure computation, very fast |
| I/O (ROS3) | 300-900ms | Dominant factor, depends on network |
| Filtering | < 1ms | Computation on loaded data |

**If I/O is the bottleneck (>90% of time):**
- Consider application-level caching
- Try larger chunk sizes for better S3 read efficiency
- Consider local caching proxy

**If HTM Search is slow (>10ms):**
- Check if index is cached (should be loaded once)
- Verify `index_data` property is cached

---

### Trixel Access Patterns

| Duplicate Rate | Interpretation |
|----------------|----------------|
| < 10% | Low spatial locality, queries widely distributed |
| 10-30% | Moderate locality, some repetition |
| > 50% | High locality, strong candidate for caching |

**For 10°×10° box:**
- 100 queries: ~14% duplicates
- 1000 queries: ~64% duplicates

---

## Advanced: Using testcontainers for Local Testing

For development/testing without hitting production S3, use VersityGW in a container:

```yaml
# docker-compose.yml
version: '3'
services:
  versity-gw:
    image: versity/versity-gw:latest
    ports:
      - "8080:8080"
    volumes:
      - ./test-data:/data
    environment:
      - VSY_ACCESS_KEY=test
      - VSY_SECRET_KEY=test
      - VSY_BUCKET=mybucket
```

Then configure:
```bash
export AWS_ENDPOINT_URL=http://localhost:8080
export AWS_ACCESS_KEY_ID=test
export AWS_SECRET_ACCESS_KEY=test
export H5ROSS3_PATH_STYLE=1
export H5ROSS3_NO_VERIFY_SSL=1  # For HTTP endpoints
```

---

## Reference: S3 URI Formats

### Valid Formats

```python
# Path-style (required for ROS3 VFD with H5ROSS3_PATH_STYLE=1)
s3://catalogs/catsHTM2.1/2MASS.hdf5

# Virtual-host style (may not work with ROS3 VFD)
catalogs.s3.amazonaws.com/catsHTM2.1/2MASS.hdf5
```

**Note:** ROS3 VFD requires path-style URLs. Set `H5ROSS3_PATH_STYLE=1` to force this.

---

## Troubleshooting Checklist

1. [ ] Are all required environment variables set?
2. [ ] Is `hdf5plugin` imported before `h5py`?
3. [ ] Is `driver='ros3'` specified in `h5py.File()`?
4. [ ] Is the S3 endpoint accessible? (`curl -v $AWS_ENDPOINT_URL`)
5. [ ] Are you using the correct URI format (path-style)?
6. [ ] Have you warmed up the cache before timing?
7. [ ] Are you closing files properly (use context managers)?

---

## Contact & Support

For issues with:
- **Credentials/access**: Contact Ampel team
- **ROS3 VFD**: Check HDF5 documentation or file an issue
- **These scripts**: Check `PROFILING_GUIDE.md` or review script source

---

## See Also

- [PERFORMANCE_BENCHMARK_RESULTS.md](./PERFORMANCE_BENCHMARK_RESULTS.md) - Benchmark results
- [CONSOLIDATED_FORMAT_SPEC.md](./app/catsHTM/CONSOLIDATED_FORMAT_SPEC.md) - File format specification
- [S3_CONNECTION_GUIDE.md](./S3_CONNECTION_GUIDE.md) - General S3 connection setup
