__version__ = "0.2.2"
from .script import *  # import all functions from the __all__ in script.py, the moment you do import catsHTM
from .cone_search_unified import cone_search as unified_cone_search  # noqa: F401
from .io_consolidated import ConsolidatedCatalog  # noqa: F401
