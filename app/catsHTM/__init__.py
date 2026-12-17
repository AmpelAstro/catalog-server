__version__ = "0.2.2"

# For backward compatibility, keep exporting from script
# But the main API is now through io_consolidated
from .io_consolidated import ConsolidatedCatalog  # noqa: F401
