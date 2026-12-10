"""保存形式ごとの SaveStrategy と、データ型から Strategy を選ぶディスパッチャ。

cv2 / PIL / open3d / pandas はオプション依存として扱う。
本モジュールをインポートしただけではこれらのライブラリを一切importしない
（型判定は duck typing で行い、実際に保存する瞬間だけ遅延importする）。
未インストールのまま該当型を保存しようとした場合のみ、分かりやすいエラーを出す。
"""

from __future__ import annotations

import csv
import pathlib
import threading
from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any


class SaveStrategy(ABC):
    """保存処理の基底クラス。新しい保存形式はこれを継承して追加する（OCP拡張ポイント）。"""

    @abstractmethod
    def save(self, path: pathlib.Path, data: Any) -> None: ...


class _OptionalDependencyError(ImportError):
    """利用者向けの安全な案内を付けた、標準Strategyの依存不足。"""


def _module_name(data: Any) -> str:
    return type(data).__module__


def _class_name(data: Any) -> str:
    return type(data).__name__


# ---------------------------------------------------------------------------
# 型判定（duck typing。対象ライブラリを import しない）
# ---------------------------------------------------------------------------
def is_dataframe(data: Any) -> bool:
    return _module_name(data).startswith("pandas.") and _class_name(data) == "DataFrame"


def is_ndarray(data: Any) -> bool:
    return _module_name(data) == "numpy" and _class_name(data) == "ndarray"


def is_point_cloud(data: Any) -> bool:
    return _module_name(data).startswith("open3d") and _class_name(data) == "PointCloud"


def is_schema_row(data: Any) -> bool:
    return isinstance(data, dict) and "fields" in data and "row" in data


def is_pil_image(data: Any) -> bool:
    return _module_name(data).startswith("PIL.") and _class_name(data) == "Image"


# ---------------------------------------------------------------------------
# 標準で用意する Strategy
# ---------------------------------------------------------------------------
class NdarrayCvStrategy(SaveStrategy):
    """numpy.ndarray を OpenCV で画像保存する（要: cv オプション依存）。"""

    SUPPORTED_EXT = {".tif", ".tiff", ".png", ".jpg", ".jpeg", ".bmp", ".webp"}

    def save(self, path: pathlib.Path, data: Any) -> None:
        try:
            import cv2
        except ImportError as exc:
            raise _OptionalDependencyError(
                "ndarray画像の保存には OpenCV (opencv-python-headless) が必要です。"
            ) from exc
        if path.suffix not in self.SUPPORTED_EXT:
            raise ValueError(f"ndarray画像では未対応の拡張子です: {path.suffix}")
        if not cv2.imwrite(str(path), data):
            raise OSError(f"画像を保存できませんでした: {path}")


class PilImageStrategy(SaveStrategy):
    """PIL.Image.Image を保存する（要: async-data-layer[pillow]）。"""

    def save(self, path: pathlib.Path, data: Any) -> None:
        data.save(path)


class DataFrameCsvStrategy(SaveStrategy):
    """pandas.DataFrame を CSV 保存する（要: pip install async-data-layer[pandas]）。"""

    def save(self, path: pathlib.Path, data: Any) -> None:
        data.to_csv(path, index=False, encoding="utf-8-sig")


class PointCloudPlyStrategy(SaveStrategy):
    """open3d.geometry.PointCloud を PLY 保存する（要: pip install async-data-layer[open3d]）。"""

    def save(self, path: pathlib.Path, data: Any) -> None:
        try:
            import open3d as o3d
        except ImportError as exc:
            raise _OptionalDependencyError(
                "PointCloudの保存には open3d が必要です。"
                " pip install async-data-layer[open3d] を実行してください。"
            ) from exc
        if path.suffix != ".ply":
            raise ValueError("PointCloud の保存には .ply 拡張子が必要です")
        if not o3d.io.write_point_cloud(str(path), data):
            raise OSError(f"点群を保存できませんでした: {path}")


class DictCsvStrategy(SaveStrategy):
    """スキーマ付き辞書（{'fields': [...], 'row': {...}}）をCSVへ1行追記する。"""

    _write_lock = threading.Lock()

    def save(self, path: pathlib.Path, data: dict) -> None:
        fields = data.get("fields")
        row = data.get("row")

        with self._write_lock:
            write_header = not path.exists()
            with open(path, "a", newline="", encoding="utf-8-sig") as f:
                writer = csv.DictWriter(f, fieldnames=fields)
                if write_header:
                    writer.writeheader()
                writer.writerow(row)


def _build_default_dispatch() -> list[tuple[Callable[[Any], bool], SaveStrategy]]:
    """型判定関数と Strategy の対応リスト。新形式追加時はここに追記するだけでよい。"""
    from .sqlite_storage import SQLiteSaveRequest, SQLiteStrategy

    return [
        (lambda data: isinstance(data, SQLiteSaveRequest), SQLiteStrategy()),
        (is_schema_row, DictCsvStrategy()),
        (is_dataframe, DataFrameCsvStrategy()),
        (is_pil_image, PilImageStrategy()),
        (is_ndarray, NdarrayCvStrategy()),
        (is_point_cloud, PointCloudPlyStrategy()),
    ]


class StrategyDispatcher:
    """データ型に応じた SaveStrategy を自動選択するディスパッチャ。"""

    def __init__(self, dispatch_table: list[tuple[Callable[[Any], bool], SaveStrategy]] | None = None) -> None:
        # 引数省略時は標準ルールを使う。'or' により、インスタンスごとに独立したリストを持たせ、
        # register() による変更が他インスタンスへ波及しないようにしている。
        self._table = dispatch_table or _build_default_dispatch()

    def resolve(self, data: Any) -> SaveStrategy:
        for predicate, strategy in self._table:
            if predicate(data):
                return strategy
        raise TypeError(f"型 {type(data).__name__} に対応する保存Strategyが登録されていません。")

    def register(self, predicate: Callable[[Any], bool], strategy: SaveStrategy) -> None:
        """新しい Strategy を先頭に追加する（OCPに基づく拡張口）。"""
        self._table.insert(0, (predicate, strategy))
