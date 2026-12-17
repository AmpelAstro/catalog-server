"""Type stubs for io_consolidated module."""

from typing import Optional, Union, List, Tuple, Any
from pathlib import Path
import numpy as np
import h5py

class ConsolidatedCatalog:
    """Reader for consolidated CATSHTM2 HDF5 catalogs."""
    
    def __init__(self, filepath: Union[str, Path]) -> None:
        ...
    
    def open(self) -> None:
        ...
    
    def close(self) -> None:
        ...
    
    def __enter__(self) -> 'ConsolidatedCatalog':
        ...
    
    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        ...
    
    @property
    def index_data(self) -> np.ndarray:
        ...
    
    @property
    def trixel_ids(self) -> np.ndarray:
        ...
    
    @property
    def trixel_offsets(self) -> np.ndarray:
        ...
    
    @property
    def col_cell(self) -> List[str]:
        ...
    
    @property
    def col_units(self) -> List[str]:
        ...
    
    @property
    def catalog_name(self) -> str:
        ...
    
    @property
    def num_columns(self) -> int:
        ...
    
    @property
    def colnames(self) -> List[str]:
        ...
    
    @property
    def colunits(self) -> List[str]:
        ...
    
    @property
    def ncols(self) -> int:
        ...
    
    def get_trixel_data(
        self,
        trixel_id: int,
        columns: Optional[Union[List[int], np.ndarray]] = None,
    ) -> np.ndarray:
        ...
    
    def htm_search_cone(
        self,
        ra: float,
        dec: float,
        radius: float,
        col_ra: int = 0,
        col_dec: int = 1,
    ) -> Tuple[np.ndarray, np.ndarray]:
        ...
    
    def cone_search(
        self,
        ra: float,
        dec: float,
        radius: float,
        col_ra: int = 0,
        col_dec: int = 1,
        only_cone: bool = False,
    ) -> Tuple[np.ndarray, List[str]]:
        ...
