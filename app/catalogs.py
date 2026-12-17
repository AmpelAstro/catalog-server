import logging
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pymongo.errors import OperationFailure

from .models import CatalogDescription
from .mongo import MongoClient, get_catq, get_mongo
from .settings import settings

log = logging.getLogger(__name__)


def catshtm_catalog_descriptions():
    """
    Parse metadata from consolidated HDF5 files.

    Only supports consolidated format. Legacy MATLAB files are no longer supported.
    Use convert_to_consolidated.py to convert legacy catalogs.
    """
    from .catsHTM.io_consolidated import ConsolidatedCatalog

    catalogs = []
    if settings.catshtm_dir is None:
        return catalogs

    # List of known catalogs
    # Note: Catalog names must match the filename on disk (without .hdf5 extension)
    # For example: 2MASS.hdf5 -> "2MASS", GAIADR2.hdf5 -> "GAIADR2"
    catalog_names = [
        "2MASS",
        "2MASSxsc",
        "AKARI",
        "APASS",
        "Cosmos",
        "DECaLS",
        "FIRST",
        "GAIADR1",
        "GAIADR2",
        "GALEX",
        "HSCv2",
        "IPHAS",
        "NEDz",
        "NVSS",
        "PS1",
        "PTFpc",
        "ROSATfsc",
        "SDSSDR10",
        "SpecSDSS",
        "SAGE",
        "IRACgc",
        "UCAC4",
        "UKIDSS",
        "VISTAviking",
        "VSTatlas",
        "VSTkids",
        "WISE",
        "XMM",
        "XMM",
    ]

    for name in catalog_names:
        try:
            # Construct path to consolidated file
            if isinstance(
                settings.catshtm_dir, str
            ) and settings.catshtm_dir.startswith("s3://"):
                filepath = f"{settings.catshtm_dir.rstrip('/')}/{name}.hdf5"
            else:
                filepath = str(Path(settings.catshtm_dir) / f"{name}.hdf5")

            cat = ConsolidatedCatalog(filepath)
            cat.open()

            catalogs.append(
                {
                    "name": name,
                    "use": "catsHTM",
                    "description": f"CATSHTM2 consolidated catalog: {name}",
                    "reference": "https://doi.org/10.1088/1538-3873/aac410",
                    "contact": "Eran Ofek <eran.ofek@weizmann.ac.il>",
                    "columns": [
                        {"name": str(c), "unit": str(u)}
                        for c, u in zip(cat.colnames, cat.colunits)
                    ],
                }
            )
            cat.close()
        except Exception as e:
            log.debug(f"Could not load catalog {name}: {e}")
            continue

    return catalogs


def extcats_catalog_descriptions() -> list[dict[str, Any]]:
    catalogs = []
    mongo = get_mongo()
    for db in mongo.list_database_names():
        if db in {"local", "config", "admin"}:
            continue
        # only return catalogs for which a CatalogQuery can be instantiated
        if (catq := get_catq(db)) is None:
            continue
        try:
            meta: dict[str, Any] = next(
                mongo[db].get_collection("meta").find({"_id": "science"}, {"_id": 0}),
                {},
            )
        except OperationFailure:
            # unauthorized
            meta = {}
        # use first entry as an example, minus index fields
        projection = {
            "_id": 0,
            **{k: 0 for k in [catq.hp_key, catq.s2d_key] if k is not None},
        }
        src: dict[str, Any] = next(catq.src_coll.find({}, projection), {})
        catalogs.append(
            {
                "name": db,
                "use": "extcats",
                "columns": [{"name": k, "unit": None} for k in src],
                "description": meta.get("description"),
                "reference": meta.get("ref"),
                "contact": f"{meta['contact']} <{meta.get('email')}>"
                if "contact" in meta
                else None,
            }
        )
    return catalogs


@lru_cache(maxsize=1)
def catalog_descriptions():
    return extcats_catalog_descriptions() + catshtm_catalog_descriptions()


router = APIRouter()


@router.get("/", response_model=list[CatalogDescription])
def list_catalogs() -> list[CatalogDescription]:
    """
    Get set of usable catalogs
    """
    return catalog_descriptions()


@router.get("/{catalog}/{name}")
def lookup(catalog: str, name: str, mongo: MongoClient):
    collection = mongo.get_database(catalog).get_collection("srcs")
    # ensure search will be indexed
    try:
        if not any(
            "name" in dict(idx["key"])
            for idx in collection.index_information().values()
        ):
            raise HTTPException(status_code=404)
    except OperationFailure:
        raise HTTPException(status_code=404)
    return collection.find_one({"name": name}, {"_id": 0, "pos": 0})
