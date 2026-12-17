"""
Tests for the unified cone search interface that supports both legacy and consolidated formats.
"""

import tempfile
import numpy as np
import pytest

from app.catsHTM.cone_search_unified import (
    cone_search,
    detect_catalog_format,
    CatalogFormat,
    cone_search_consolidated,
)
from app.catsHTM.io_consolidated import ConsolidatedCatalog
from app.catsHTM import params


@pytest.fixture
def sample_consolidated_catalog(tmp_path):
    """Create a minimal consolidated catalog for testing."""
    import h5py
    
    filepath = tmp_path / "TEST.hdf5"
    
    # Create a minimal consolidated catalog
    with h5py.File(filepath, 'w') as f:
        # Minimal index data (13 rows, 1 column for simplicity)
        index = np.zeros((13, 1))
        index[12, 0] = 10  # 10 sources in this node
        f.create_dataset('index', data=index)
        
        # Trixel IDs and offsets
        trixel_ids = np.array([1, 2, 3])
        trixel_offsets = np.array([0, 5, 10])
        f.create_dataset('trixel_ids', data=trixel_ids)
        f.create_dataset('trixel_offsets', data=trixel_offsets)
        
        # Column metadata
        colnames = ['RA', 'Dec', 'Mag']
        colunits = ['deg', 'deg', 'mag']
        f.create_dataset('ColCell', data=np.array([c.encode('utf-8') for c in colnames]))
        f.create_dataset('ColUnits', data=np.array([u.encode('utf-8') for u in colunits]))
        
        # Catalog data (10 stars, 3 columns)
        catalog_data = np.random.randn(10, 3)
        f.create_dataset('catalog', data=catalog_data)
        
        # Metadata
        f.attrs['catalog_name'] = 'TEST'
        f.attrs['num_trixels'] = 3
        f.attrs['num_columns'] = 3
        f.attrs['total_stars'] = 10
    
    return filepath


class TestDetectCatalogFormat:
    """Tests for format detection."""
    
    def test_detect_legacy_format(self, tmp_path):
        """Test detection of legacy format."""
        # Create a legacy-style directory structure
        # get_CatDir("GAIADR2") returns "GAIA/DR2"
        from app.catsHTM.io import get_CatDir
        cat_dir = tmp_path / get_CatDir("GAIADR2")
        cat_dir.mkdir(parents=True)
        
        # Create index file
        index_file = cat_dir / "GAIADR2_htm.hdf5"
        with open(index_file, 'wb') as f:
            f.write(b'dummy')
        
        fmt = detect_catalog_format(str(tmp_path), "GAIADR2")
        assert fmt == CatalogFormat.LEGACY
    
    def test_detect_consolidated_format(self, tmp_path):
        """Test detection of consolidated format."""
        filepath = tmp_path / "TEST.hdf5"
        filepath.touch()
        
        fmt = detect_catalog_format(str(tmp_path), "TEST")
        assert fmt == CatalogFormat.CONSOLIDATED


class TestConeSearchConsolidated:
    """Tests for consolidated format cone search."""
    
    def test_import(self):
        """Test that the unified module can be imported."""
        from app.catsHTM.cone_search_unified import cone_search
        assert callable(cone_search)
    
    def test_consolidated_catalog_opens(self, sample_consolidated_catalog):
        """Test that we can open a consolidated catalog."""
        cat = ConsolidatedCatalog(str(sample_consolidated_catalog))
        cat.open()
        assert cat.is_open
        assert cat.num_trixels == 3
        assert cat.total_stars == 10
        cat.close()


class TestBackwardCompatibility:
    """Ensure backward compatibility with legacy code."""
    
    def test_cone_search_signature(self):
        """Test that cone_search has the expected signature."""
        import inspect
        sig = inspect.signature(cone_search)
        
        # Check that all expected parameters are present
        expected_params = ['CatName', 'RA', 'Dec', 'Radius', 'catalogs_dir']
        for param in expected_params:
            assert param in sig.parameters, f"Missing parameter: {param}"


# Integration test - requires actual catalog files
@pytest.mark.skip(reason="Requires actual catalog files")
class TestWithRealCatalogs:
    """Tests with real catalog files (skipped by default)."""
    
    def test_legacy_catalog_query(self):
        """Test querying a legacy catalog."""
        # This would require setting up CATSHTM_DIR
        pass
    
    def test_consolidated_catalog_query(self):
        """Test querying a consolidated catalog."""
        # This would require a consolidated catalog file
        pass
