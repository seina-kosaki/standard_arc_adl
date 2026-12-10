from __future__ import annotations

import pathlib
from collections.abc import Callable
from typing import Any

from .async_queue import SaveHandle, SaveResult
from .base_model import BaseLogModel
from .config import DataManagerConfig, ModelNamespace
from .strategies import SaveStrategy


class DataLayer:
    models: ModelNamespace
    sqlite_models: ModelNamespace

    def __init__(
        self,
        config: DataManagerConfig | str | pathlib.Path,
        stub_path: str | pathlib.Path | None = None,
    ) -> None: ...
    def init_layer(self, layer_name: str, prefix: str | None = None) -> pathlib.Path: ...
    def init_group(self, layer_name: str) -> pathlib.Path: ...
    def create_named_dir(self, layer_name: str, dir_name: str) -> pathlib.Path: ...
    def save_async(self, task: str, data: Any, ext: str, name_base: str) -> SaveHandle: ...
    def save_async_named(
        self, layer_name: str, dir_name: str, data: Any, ext: str, name_base: str
    ) -> SaveHandle: ...
    def save_to_named_dir(
        self, layer_name: str, dir_name: str, data: Any, ext: str, name_base: str
    ) -> SaveHandle: ...
    def resolve_save_path(self, task: str, name_base: str, ext: str) -> pathlib.Path: ...
    def save_async_csv(
        self,
        schema_key: str,
        row: dict[str, Any],
        base_path: pathlib.Path | None = None,
        layer_name: str | None = None,
        file_name: str | None = None,
    ) -> SaveHandle: ...
    def save_csv_with_schema(
        self,
        schema_key: str,
        row: dict[str, Any],
        base_path: pathlib.Path | None = None,
        layer_name: str | None = None,
        file_name: str | None = None,
    ) -> SaveHandle: ...
    def save_async_sqlite(
        self,
        schema_key: str,
        row: dict[str, Any],
        base_path: pathlib.Path | None = None,
        layer_name: str | None = None,
    ) -> SaveHandle: ...
    def save_async_sqlite_model(
        self,
        model: Any,
        base_path: pathlib.Path | None = None,
        layer_name: str | None = None,
    ) -> SaveHandle: ...
    def save_async_model(
        self,
        model: BaseLogModel,
        base_path: pathlib.Path | None = None,
        layer_name: str | None = None,
        file_name: str | None = None,
    ) -> SaveHandle: ...
    def save_async_schema_log(
        self,
        model: BaseLogModel,
        base_path: pathlib.Path | None = None,
        layer_name: str | None = None,
        file_name: str | None = None,
    ) -> SaveHandle: ...
    def register_strategy(
        self, predicate: Callable[[Any], bool], strategy: SaveStrategy
    ) -> None: ...
    def shutdown(self, timeout: float | None = None) -> list[SaveResult]: ...
    def layer_path(self, layer_name: str) -> pathlib.Path | None: ...
    def layer_id(self, layer_name: str) -> int: ...
