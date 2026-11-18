from __future__ import annotations

import pathlib
from collections.abc import Callable
from typing import Any


class SaveStrategy:
    def save(self, path: pathlib.Path, data: Any) -> None: ...


def is_dataframe(data: Any) -> bool: ...
def is_ndarray(data: Any) -> bool: ...
def is_point_cloud(data: Any) -> bool: ...
def is_schema_row(data: Any) -> bool: ...
def is_pil_image(data: Any) -> bool: ...


class NdarrayCvStrategy(SaveStrategy):
    SUPPORTED_EXT: set[str]

    def save(self, path: pathlib.Path, data: Any) -> None: ...


class PilImageStrategy(SaveStrategy):
    def save(self, path: pathlib.Path, data: Any) -> None: ...


class DataFrameCsvStrategy(SaveStrategy):
    def save(self, path: pathlib.Path, data: Any) -> None: ...


class PointCloudPlyStrategy(SaveStrategy):
    def save(self, path: pathlib.Path, data: Any) -> None: ...


class DictCsvStrategy(SaveStrategy):
    def save(self, path: pathlib.Path, data: dict[str, Any]) -> None: ...


class StrategyDispatcher:
    def __init__(
        self,
        dispatch_table: list[tuple[Callable[[Any], bool], SaveStrategy]] | None = None,
    ) -> None: ...
    def resolve(self, data: Any) -> SaveStrategy: ...
    def register(self, predicate: Callable[[Any], bool], strategy: SaveStrategy) -> None: ...
