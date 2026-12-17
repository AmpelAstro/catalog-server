import math
from functools import lru_cache, singledispatch
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
from astropy.coordinates import SkyCoord
from astropy.table import Table
from extcats.catquery_utils import get_closest, get_distances
from fastapi import APIRouter

from .catsHTM.celestial import sphere_distance_fast
from .catsHTM.io_consolidated import ConsolidatedCatalog
from .catsHTM.script import htm_search_cone
from .models import CatalogItem, CatsHTMQueryItem, ConeSearchRequest, ExtcatsQueryItem
from .mongo import CatalogQuery, get_catq
from .settings import Settings, settings

if TYPE_CHECKING:
    from astropy.table.row import Row


class CatalogNotFoundError(ValueError):
    """Raised when a requested catalog is not found."""
    pass


@lru_cache(maxsize=settings.catshtm_cache_size)
def get_consolidated_catalog(cat_name: str) -> ConsolidatedCatalog:
    """
    Get or create a ConsolidatedCatalog instance for a given catalog.

    Uses LRU cache with configurable size from settings (default: 32).

    Args:
        cat_name: Name of the catalog (e.g., 'GAIADR2')

    Returns:
        Open ConsolidatedCatalog instance

    Raises:
        ValueError: If CATSHTM_DIR is not configured
    """
    # Get fresh settings to pick up any environment variable changes
    # (important for tests where CATSHTM_DIR is set by fixtures)
    current_settings = Settings()
    if current_settings.catshtm_dir is None:
        raise ValueError("CATSHTM_DIR not configured")

    catalogs_dir = str(current_settings.catshtm_dir)
    
    # Construct path to consolidated file
    if catalogs_dir.startswith("s3://"):
        filepath = f"{catalogs_dir.rstrip('/')}/{cat_name}.hdf5"
    else:
        filepath = str(Path(catalogs_dir) / f"{cat_name}.hdf5")

    # Check if file exists before trying to open
    if not Path(filepath).exists() and not catalogs_dir.startswith("s3://"):
        raise CatalogNotFoundError(f"Catalog '{cat_name}' not found")

    cat = ConsolidatedCatalog(filepath)
    cat.open()
    return cat


def cone_search_consolidated(
    cat: ConsolidatedCatalog,
    RA: float,
    Dec: float,
    Radius: float,
    RadiusUnits: str = "arcsec",
    ColRa: int = 0,
    ColDec: int = 1,
    OnlyCone: bool = True,
    verbose: bool = False,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Perform a cone search on a consolidated format catalog.

    Args:
        cat: Open ConsolidatedCatalog instance
        RA: Right ascension in radians
        Dec: Declination in radians
        Radius: Search radius in arcseconds
        RadiusUnits: Units for radius (default: 'arcsec')
        ColRa: Column index for RA (default: 0)
        ColDec: Column index for Dec (default: 1)
        OnlyCone: If True, filter to only sources within cone
        verbose: If True, log debug information

    Returns:
        Tuple of (star_data, column_names)
        Where star_data shape is (n_sources, n_columns)
    """
    import structlog

    logger = structlog.get_logger(__name__)

    # Convert radius to radians
    if RadiusUnits == "arcsec":
        Radius_rad = Radius / (180.0 / math.pi * 3600)
    else:
        Radius_rad = Radius

    if verbose:
        logger.debug(f"Searching catalog: {cat.catalog_name}")

    # Get index data
    index_data = cat.index_data

    # Perform HTM search
    # Note: htm_search_cone returns 0-based node column indices
    node_columns = htm_search_cone(index_data, RA, Dec, Radius_rad)

    # Convert to 1-based trixel IDs
    trixel_ids_from_search = [nc + 1 for nc in node_columns]

    # Filter to only trixels that exist in our catalog
    # Note: We don't filter by index count here because some catalogs have
    # unreliable index data (NaN counts). We'll let get_trixel_data handle
    # empty trixels by returning empty arrays.
    matching_trixel_ids = []
    for tid in trixel_ids_from_search:
        if tid in cat.trixel_ids:
            matching_trixel_ids.append(tid)

    if verbose:
        logger.debug(f"Found {len(matching_trixel_ids)} matching trixels")

    if len(matching_trixel_ids) == 0:
        if verbose:
            logger.info("No trixels intersect the cone")
        return np.empty((0, cat.num_columns)), np.array(cat.colnames)

    # matching_trixel_ids already contains the actual trixel IDs

    # Collect data from all matching trixels
    all_stars = []
    for tid in matching_trixel_ids:
        try:
            star_data = cat.get_trixel_data(int(tid))
            if OnlyCone and len(star_data) > 0:
                # Apply celestial distance filter (great-circle distance on unit sphere)
                star_ras = star_data[:, ColRa]
                star_dec = star_data[:, ColDec]
                angular_distances = sphere_distance_fast(
                    np.full_like(star_ras, RA),
                    np.full_like(star_dec, Dec),
                    star_ras,
                    star_dec,
                )
                mask = angular_distances < Radius_rad
                star_data = star_data[mask]
            all_stars.append(star_data)
        except (KeyError, IndexError) as e:
            if verbose:
                logger.warning(f"Failed to load trixel {tid}: {e}")
            continue

    if len(all_stars) == 0:
        return np.empty((0, cat.num_columns)), np.array(cat.colnames)

    # Concatenate all star data
    result = np.concatenate(all_stars, axis=0)

    return result, np.array(cat.colnames)


def sanitize_json(obj):
    if isinstance(obj, dict):
        return {k: sanitize_json(v) for k, v in obj.items()}
    elif isinstance(obj, (tuple, list)):
        return [sanitize_json(v) for v in obj]
    elif isinstance(obj, float) and math.isnan(obj):
        return None
    elif hasattr(obj, "tolist"):
        # general conversion from numpy to python types
        return obj.tolist()
    else:
        return obj


def table_to_json(
    table: "Table",
    allow_keys: set[str] | None,
    disallow_keys: set[str] | None = None,
) -> list[dict[str, Any]]:
    if disallow_keys is None:
        disallow_keys = set()
    keys = table.keys()
    rows = [
        {
            k: sanitize_json(v)
            for k, v in zip(keys, row)
            if (allow_keys is None or k in allow_keys)
        }
        for row in table.iterrows()
    ]
    for row in rows:
        assert not any(isinstance(c, np.int64) for c in row.values())
    return [
        {
            k: sanitize_json(v)
            for k, v in zip(keys, np.asarray(row).tolist())
            if (allow_keys is None or k in allow_keys) and (k not in disallow_keys)
        }
        for row in table.iterrows()
    ]


def row_to_json(
    row: "Row",
    allow_keys: set[str] | None,
    disallow_keys: set[str] | None = None,
) -> dict[str, Any]:
    if disallow_keys is None:
        disallow_keys = set()
    keys = row.table.keys()
    return {
        k: sanitize_json(v)
        for k, v in zip(keys, row)
        if (allow_keys is None or k in allow_keys) and (k not in disallow_keys)
    }


@singledispatch
def search_any_item(item, coord: SkyCoord) -> bool:
    raise NotImplementedError
    return False


@singledispatch
def search_nearest_item(item, coord: SkyCoord):
    raise NotImplementedError
    return False


@singledispatch
def search_all_item(item, coord: SkyCoord) -> list[CatalogItem] | None:
    raise NotImplementedError
    return None


@search_any_item.register  # type: ignore[no-redef]
def _(item: CatsHTMQueryItem, coord: SkyCoord) -> bool:
    try:
        cat = get_consolidated_catalog(item.name)
    except ValueError:
        return False
    srcs, _colnames = cone_search_consolidated(
        cat,
        coord.ra.rad,
        coord.dec.rad,
        item.rs_arcsec,
        ColRa=0,
        ColDec=1,
        OnlyCone=True,
    )
    return len(srcs) > 0


@search_nearest_item.register  # type: ignore[no-redef]
def _(item: CatsHTMQueryItem, coord: SkyCoord) -> CatalogItem | None:  # type: ignore[no-redef]
    try:
        cat = get_consolidated_catalog(item.name)
    except ValueError:
        return None
    srcs, colnames = cone_search_consolidated(
        cat,
        coord.ra.rad,
        coord.dec.rad,
        item.rs_arcsec,
        ColRa=0,
        ColDec=1,
        OnlyCone=True,
    )
    if len(srcs) == 0:
        return None
    srcs_tab = Table(np.asarray(srcs), names=colnames)
    srcs_tab["_ra"] = np.degrees(srcs_tab[colnames[0]])
    srcs_tab["_dec"] = np.degrees(srcs_tab[colnames[1]])
    row, dist = get_closest(
        coord.ra.degree,
        coord.dec.degree,
        srcs_tab,
        "_ra",
        "_dec",
    )
    output_keys = set(colnames if item.keys_to_append is None else item.keys_to_append)
    return CatalogItem(body=row_to_json(row, output_keys), dist_arcsec=dist)


@search_all_item.register  # type: ignore[no-redef]
def _(item: CatsHTMQueryItem, coord: SkyCoord) -> list[CatalogItem] | None:
    try:
        cat = get_consolidated_catalog(item.name)
    except ValueError:
        # CATSHTM_DIR not configured
        return None
    srcs, colnames = cone_search_consolidated(
        cat,
        coord.ra.rad,
        coord.dec.rad,
        item.rs_arcsec,
        ColRa=0,
        ColDec=1,
        OnlyCone=True,
    )
    if len(srcs) == 0:
        return None
    srcs_tab = Table(np.asarray(srcs), names=colnames)
    srcs_tab["_ra"] = np.degrees(srcs_tab[colnames[0]])
    srcs_tab["_dec"] = np.degrees(srcs_tab[colnames[1]])
    dists = get_distances(
        coord.ra.degree,
        coord.dec.degree,
        srcs_tab,
        "_ra",
        "_dec",
    )
    output_keys = set(colnames if item.keys_to_append is None else item.keys_to_append)
    rows = table_to_json(srcs_tab, output_keys)
    return [
        CatalogItem(
            body=row,
            dist_arcsec=dist,
        )
        for row, dist in zip(rows, dists)
    ]


@search_any_item.register  # type: ignore[no-redef]
def _(item: ExtcatsQueryItem, coord: SkyCoord) -> bool:
    # sic
    if (catq := get_catq(item.name)) is None:
        raise ValueError(f"{item.name} is not a valid extcats catalog")
    else:
        return catq.binaryserach(
            coord.ra.deg,
            coord.dec.deg,
            item.rs_arcsec,
            pre_filter=item.pre_filter,
            post_filter=item.post_filter,
        )


def get_catq_with_projection(
    item: ExtcatsQueryItem,
) -> tuple[CatalogQuery, dict[str, Any], set[str] | None, set[str]]:
    if (catq := get_catq(item.name)) is None:
        raise ValueError(f"{item.name} is not a valid extcats catalog")
    # do not return structured index fields
    remove_keys = {k for k in [catq.hp_key, catq.s2d_key] if k is not None}
    remove_keys.update({"_ra", "_dec"})
    if item.keys_to_append is None:
        projection = {"_id": 0}
        output_keys = None
    else:
        projection = {
            "pos": 1,
            catq.ra_key: 1,
            catq.dec_key: 1,
            **{k: 1 for k in item.keys_to_append},
        }
        output_keys = set(item.keys_to_append).difference({"_id"}.union(remove_keys))
    return catq, projection, output_keys, remove_keys


@search_nearest_item.register  # type: ignore[no-redef]
def _(item: ExtcatsQueryItem, coord: SkyCoord) -> CatalogItem | None:  # type: ignore[no-redef]
    catq, projection, allow_keys, disallow_keys = get_catq_with_projection(item)
    row, dist = catq.findclosest(
        coord.ra.deg,
        coord.dec.deg,
        item.rs_arcsec,
        projection=projection,
        pre_filter=item.pre_filter,
        post_filter=item.post_filter,
    )
    if row:
        return CatalogItem(
            body=row_to_json(row, allow_keys, disallow_keys),
            dist_arcsec=dist,
        )
    else:
        return None


@search_all_item.register  # type: ignore[no-redef]
def _(item: ExtcatsQueryItem, coord: SkyCoord) -> list[CatalogItem] | None:
    catq, projection, allow_keys, disallow_keys = get_catq_with_projection(item)
    srcs_tab = catq.findwithin(
        coord.ra.deg,
        coord.dec.deg,
        item.rs_arcsec,
        projection=projection,
        pre_filter=item.pre_filter,
        post_filter=item.post_filter,
    )
    if srcs_tab:
        dists = get_distances(
            coord.ra.degree,
            coord.dec.degree,
            srcs_tab,
            catq.ra_key,
            catq.dec_key,
        )
        rows = table_to_json(srcs_tab, allow_keys, disallow_keys)
        return [
            CatalogItem(body=row, dist_arcsec=dist) for row, dist in zip(rows, dists)
        ]
    else:
        return None


router = APIRouter()


@router.post("/any", response_model=list[bool])
def search_any(request: ConeSearchRequest) -> list[bool]:
    """
    Are there sources in the search radius?
    """
    coord = SkyCoord(request.ra_deg, request.dec_deg, unit="deg")
    return [search_any_item(item, coord) for item in request.catalogs]


@router.post("/nearest", response_model=list[CatalogItem | None])
def search_nearest(request: ConeSearchRequest) -> list[CatalogItem | None]:
    """
    Find nearest source in search radius
    """
    coord = SkyCoord(request.ra_deg, request.dec_deg, unit="deg")
    return [search_nearest_item(item, coord) for item in request.catalogs]


@router.post("/all", response_model=list[list[CatalogItem] | None])
def search_all(request: ConeSearchRequest) -> list[list[CatalogItem] | None]:
    """
    Find all sources in the search radius
    """
    coord = SkyCoord(request.ra_deg, request.dec_deg, unit="deg")
    return [search_all_item(item, coord) for item in request.catalogs]
