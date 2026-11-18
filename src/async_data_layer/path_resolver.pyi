from __future__ import annotations

import pathlib

from .config import DirectoryConfig


def sanitize_file_name(name: str) -> str: ...


class PathResolver:
    def __init__(self, config: DirectoryConfig) -> None: ...
    def resolve(
        self,
        task: str,
        name_base: str,
        ext: str,
        layer_paths: dict[str, pathlib.Path],
        reserve: bool = True,
    ) -> pathlib.Path: ...
    def resolve_in_dir(
        self,
        directory: pathlib.Path,
        name_base: str,
        ext: str,
        reserve: bool = True,
    ) -> pathlib.Path: ...
    def resolve_schema_csv(
        self,
        schema_key: str,
        base_path: pathlib.Path,
        file_name: str | None = None,
    ) -> pathlib.Path: ...
