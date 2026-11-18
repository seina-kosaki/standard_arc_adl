"""保存リクエストをワーカースレッドへオフロードする非同期キュー。"""

from __future__ import annotations

import logging
import pathlib
import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .strategies import StrategyDispatcher, _OptionalDependencyError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SaveResult:
    path: pathlib.Path
    succeeded: bool
    error: Exception | None = None


class SaveHandle:
    def __init__(self, path: pathlib.Path) -> None:
        self.path = path
        self._event = threading.Event()
        self._result: SaveResult | None = None

    def _finish(self, result: SaveResult) -> None:
        self._result = result
        self._event.set()

    def wait(self, timeout: float | None = None) -> SaveResult:
        if timeout is not None and timeout < 0:
            raise ValueError("timeout は0以上で指定してください。")
        if not self._event.wait(timeout):
            raise TimeoutError(f"保存完了を{timeout}秒以内に確認できませんでした: {self.path}")
        return self._result


class AsyncSaveQueue:
    """保存タスクをキューに積み、完了結果を保持する単一ワーカー。"""

    _SENTINEL = object()

    def __init__(self, dispatcher: StrategyDispatcher) -> None:
        self._dispatcher = dispatcher
        self._queue: queue.Queue = queue.Queue()
        self._lock = threading.Lock()
        self._closed = False
        self._handles: list[SaveHandle] = []
        self._worker = threading.Thread(target=self._run, daemon=True)
        self._worker.start()

    def enqueue(self, path: pathlib.Path, data: Any) -> SaveHandle:
        return self.enqueue_with_path(lambda: path, data)

    def enqueue_with_path(self, path_factory: Callable[[], pathlib.Path], data: Any) -> SaveHandle:
        with self._lock:
            if self._closed:
                raise RuntimeError("終了処理中のため、新しい保存要求は登録できません。")
            path = path_factory()
            handle = SaveHandle(path)
            self._handles.append(handle)
            self._queue.put((handle, data))
        return handle

    def shutdown(self, timeout: float | None = None) -> list[SaveResult]:
        if timeout is not None and timeout < 0:
            raise ValueError("timeout は0以上で指定してください。")
        deadline = None if timeout is None else time.monotonic() + timeout
        with self._lock:
            if not self._closed:
                self._closed = True
                self._queue.put(self._SENTINEL)

        remaining = None if deadline is None else max(0.0, deadline - time.monotonic())
        self._worker.join(timeout=remaining)
        if self._worker.is_alive():
            raise TimeoutError("保存処理の終了が指定時間内に完了しませんでした。")
        return [handle.wait() for handle in self._handles]

    def _run(self) -> None:
        while True:
            item = self._queue.get()
            try:
                if item is self._SENTINEL:
                    return
                handle, data = item
                try:
                    handle.path.parent.mkdir(parents=True, exist_ok=True)
                    strategy = self._dispatcher.resolve(data)
                    strategy.save(handle.path, data)
                except Exception as exc:
                    handle._finish(SaveResult(handle.path, False, exc))
                    if isinstance(exc, _OptionalDependencyError):
                        logger.warning(
                            "async_data_layer: 保存に失敗しました: %s (ImportError: %s)",
                            handle.path,
                            exc,
                        )
                    else:
                        logger.warning(
                            "async_data_layer: 保存に失敗しました: %s (%s)",
                            handle.path,
                            type(exc).__name__,
                        )
                else:
                    handle._finish(SaveResult(handle.path, True))
                    logger.info("async_data_layer: 保存しました: %s", handle.path)
            finally:
                self._queue.task_done()
