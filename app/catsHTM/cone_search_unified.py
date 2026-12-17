"""
Unified cone search interface supporting both legacy and consolidated CATSHTM2 formats.

This module provides a single entry point for cone searches that automatically detects
whether a catalog is in legacy (multi-file) or consolidated (single-file) format and
routes to the appropriate implementation.
"""

import math
from pathlib import Path
from typing import cast, Optional, Tuple

import numpy as np
import structlog

from . import io, params
from .io_consolidated import ConsolidatedCatalog
from .script import cone_search as legacy_cone_search  # type: ignore

logger = structlog.get_logger(__name__)

__all__ = ["cone_search", "detect_catalog_format", "CatalogFormat"]


class CatalogFormat:
    """Enumeration of supported catalog formats."""
    LEGACY = "legacy"
    CONSOLIDATED = "consolidated"


def detect_catalog_format(catalogs_dir: str, cat_name: str) -> str:
    """
    Detect whether a catalog is in legacy or consolidated format.
    
    Heuristics:
    - Consolidated: Single file named {CAT_NAME}.hdf5 in the catalogs_dir
    - Legacy: Directory structure with {CAT_NAME}_htm.hdf5 index file
    
    Args:
        catalogs_dir: Base directory or S3 URI containing catalogs
        cat_name: Name of the catalog (e.g., 'GAIADR2')
        
    Returns:
        Either CatalogFormat.LEGACY or CatalogFormat.CONSOLIDATED
    """
    # For S3 URIs, we need to check differently
    if catalogs_dir.startswith("s3://"):
        # Try to check if consolidated file exists
        consolidated_path = f"{catalogs_dir.rstrip('/')}/{cat_name}.hdf5"
        try:
            # Quick probe - try to open as consolidated
            cat = ConsolidatedCatalog(consolidated_path)
            cat.open()
            cat.close()
            logger.debug(f"Detected consolidated format for {cat_name} at {consolidated_path}")
            return CatalogFormat.CONSOLIDATED
        except Exception:
            # If it fails, assume legacy
            logger.debug(f"Assuming legacy format for {cat_name}")
            return CatalogFormat.LEGACY
    else:
        # Local filesystem
        base_path = Path(catalogs_dir)
        
        # Check for consolidated file
        consolidated_file = base_path / f"{cat_name}.hdf5"
        if consolidated_file.exists():
            logger.debug(f"Detected consolidated format for {cat_name} at {consolidated_file}")
            return CatalogFormat.CONSOLIDATED
        
        # Check for legacy directory structure
        cat_dir = io.get_CatDir(cat_name)
        index_file = base_path / cat_dir / (params.IndexFileTemplate % cat_name)
        if index_file.exists():
            logger.debug(f"Detected legacy format for {cat_name} at {index_file}")
            return CatalogFormat.LEGACY
        
        # Fallback: try consolidated first, then legacy
        logger.warning(f"Could not determine format for {cat_name}, trying consolidated...")
        return CatalogFormat.CONSOLIDATED


def cone_search_consolidated(
    CatName: str,
    RA: float,
    Dec: float,
    Radius: float,
    catalogs_dir: str = "./data",
    RadiusUnits: str = "arcsec",
    ColRa: int = 0,
    ColDec: int = 1,
    OnlyCone: bool = True,
    verbose: bool = False,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Perform a cone search on a consolidated format catalog.
    
    Args:
        Same as legacy cone_search, plus:
        verbose: If True, log debug information
        
    Returns:
        Tuple of (star_data, column_names, column_units)
    """
    # Convert radius to radians
    if RadiusUnits == "arcsec":
        Radius_rad = Radius / (180.0 / math.pi * 3600)
    else:
        Radius_rad = Radius
    
    # Construct path to consolidated file
    if catalogs_dir.startswith("s3://"):
        filepath = f"{catalogs_dir.rstrip('/')}/{CatName}.hdf5"
    else:
        filepath = str(Path(catalogs_dir) / f"{CatName}.hdf5")
    
    if verbose:
        logger.debug(f"Opening consolidated catalog: {filepath}")
    
    # Open the catalog
    cat = ConsolidatedCatalog(filepath)
    cat.open()
    
    try:
        # Get index data
        index_data = cat.index_data
        
        # Perform HTM search
        from .script import htm_search_cone
        trixel_ids = htm_search_cone(index_data, RA, Dec, Radius_rad)
        
        # Filter to only trixels with sources
        # In consolidated format, index row 12 contains the count of sources
        index_arr = np.asarray(cat._file['index'])  # type: ignore
        trixel_ids = np.array([tid for tid in trixel_ids if index_arr[12, tid] > 0])
        
        if verbose:
            logger.debug(f"Found {len(trixel_ids)} matching trixels")
        
        if len(trixel_ids) == 0:
            if verbose:
                logger.info("No trixels intersect the cone")
            return np.empty((0,)), np.array([]), np.array([])
        
        # Collect data from all matching trixels
        all_stars = []
        for tid in trixel_ids:
            # In consolidated format, trixel IDs in the index are 0-based
            # but the actual trixel_id might be different
            # Need to map from index position to actual trixel ID
            # For now, use the position directly (this assumes index order matches)
            try:
                star_data = cat.get_trixel_data(int(tid))
                if OnlyCone:
                    # Apply distance filter
                    RaCol = ColRa
                    DecCol = ColDec
                    distances = np.sqrt(
                        (star_data[:, RaCol] - RA) ** 2 +
                        (star_data[:, DecCol] - Dec) ** 2
                    )
                    mask = distances < Radius_rad
                    star_data = star_data[mask]
                all_stars.append(star_data)
            except (KeyError, IndexError) as e:
                if verbose:
                    logger.warning(f"Failed to load trixel {tid}: {e}")
                continue
        
        if len(all_stars) == 0:
            return np.empty((0,)), np.array([]), np.array([])
        
        # Concatenate all star data
        result = np.concatenate(all_stars, axis=0)
        
        # Get column names and units
        colnames = np.array(cat.colnames)
        colunits = np.array(cat.colunits)
        
        return result.T, colnames, colunits
        
    finally:
        cat.close()


def cone_search(
    CatName: str,
    RA: float,
    Dec: float,
    Radius: float,
    catalogs_dir: str = "./data",
    RadiusUnits: str = "arcsec",
    IndexFileTemplate: Optional[str] = None,
    CatFileTemplate: Optional[str] = None,
    htmTemplate: Optional[str] = None,
    NcatinFile: Optional[int] = None,
    IndexVarname: Optional[str] = None,
    ColCelFile: Optional[str] = None,
    ColRa: int = 0,
    ColDec: int = 1,
    OnlyCone: bool = True,
    OutType: str = "np_array",
    verbose: bool = False,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Unified cone search that automatically detects and uses the appropriate format.
    
    This function maintains backward compatibility with the legacy cone_search signature
    while adding automatic format detection.
    
    Args:
        CatName: Catalog name (e.g., 'GAIADR2')
        RA: Right ascension in radians
        Dec: Declination in radians
        Radius: Search radius
        catalogs_dir: Base directory or S3 URI for catalogs
        RadiusUnits: Units for radius (default: 'arcsec')
        IndexFileTemplate: Template for index file (legacy only)
        CatFileTemplate: Template for catalog files (legacy only)
        htmTemplate: Template for HTM dataset names (legacy only)
        NcatinFile: Number of trixels per file (legacy only)
        IndexVarname: Variable name for index data (legacy only)
        ColCelFile: Template for ColCell file (legacy only)
        ColRa: Column index for RA (default: 0)
        ColDec: Column index for Dec (default: 1)
        OnlyCone: If True, filter to only sources within cone
        OutType: Output type (currently only 'np_array' supported)
        verbose: If True, log debug information
        
    Returns:
        Tuple of (star_data, column_names, column_units)
        Where star_data is transposed (shape: n_columns x n_sources)
    """
    # Use params for defaults
    if IndexFileTemplate is None:
        IndexFileTemplate = params.IndexFileTemplate
    if CatFileTemplate is None:
        CatFileTemplate = params.CatFileTemplate
    if htmTemplate is None:
        htmTemplate = params.htmTemplate
    if NcatinFile is None:
        NcatinFile = cast(int, params.NcatinFile)
    if ColCelFile is None:
        ColCelFile = params.ColCelFile
    
    # Detect catalog format
    fmt = detect_catalog_format(catalogs_dir, CatName)
    
    if verbose:
        logger.debug(f"Catalog {CatName}: detected format={fmt}")
    
    if fmt == CatalogFormat.CONSOLIDATED:
        return cone_search_consolidated(
            CatName,
            RA,
            Dec,
            Radius,
            catalogs_dir=catalogs_dir,
            RadiusUnits=RadiusUnits,
            ColRa=ColRa,
            ColDec=ColDec,
            OnlyCone=OnlyCone,
            verbose=verbose,
        )
    else:
        # Legacy format
        return legacy_cone_search(
            CatName,
            RA,
            Dec,
            Radius,
            catalogs_dir=catalogs_dir,
            RadiusUnits=RadiusUnits,
            IndexFileTemplate=IndexFileTemplate,
            CatFileTemplate=CatFileTemplate,
            htmTemplate=htmTemplate,
            NcatinFile=float(NcatinFile),  # type: ignore
            IndexVarname=IndexVarname,
            ColCelFile=ColCelFile,
            ColRa=ColRa,
            ColDec=ColDec,
            OnlyCone=OnlyCone,
            OutType=OutType,
            verbose=verbose,
        )
