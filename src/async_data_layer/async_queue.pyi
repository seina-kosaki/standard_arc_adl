from __future__ import annotations

import pathlib
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .strategies import StrategyDispatcher


@dataclass(frozen=True)
class SaveResult:
    path: pathlib.Path
    succeeded: bool
    error: Exception | None = None


class SaveHandle:
    path: pathlib.Path

    def __init__(self, path: pathlib.Path) -> None: ...
    def wait(self, timeout: float | None = None) -> SaveResult: ...


class AsyncSaveQueue:
    def __init__(self, dispatcher: StrategyDispatcher) -> None: ...
    def enqueue(self, path: pathlib.Path, data: Any) -> SaveHandle: ...
    def enqueue_with_path(
        self, path_factory: Callable[[], pathlib.Path], data: Any
    ) -> SaveHandle: ...
    def shutdown(self, timeout: float | None = None) -> list[SaveResult]: ...
