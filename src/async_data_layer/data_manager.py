"""DataLayer: 公開API本体。

YAML を渡すだけで、階層的なディレクトリ構造の初期化・スキーマ由来のモデル構築・
非同期保存までを一括して提供する。特定アプリケーションのパスや定数には一切依存しない
（すべてコンストラクタに渡した yaml_path / DataManagerConfig だけから動作する）。
"""

from __future__ import annotations

import logging
import pathlib
import re
import threading
import warnings
from collections.abc import Callable
from datetime import datetime
from typing import Any

from .async_queue import AsyncSaveQueue, SaveHandle, SaveResult
from .base_model import BaseLogModel
from .config import DataManagerConfig, ModelNamespace
from .path_resolver import PathResolver, sanitize_file_name
from .strategies import SaveStrategy, StrategyDispatcher

logger = logging.getLogger(__name__)
_AUTO_LAYER_LOCK = threading.Lock()


class DataLayer:
    """データ管理層（公開API）。

    使い方::

        dl = DataLayer("save_data.yaml")   # これだけで階層・モデルがすべて準備される

        # スキーマ由来のモデルクラスへは dl.models.<schema_key> でアクセスする
        # （旧: from data_layer.log_models import PackingLogModel の代替。
        #   generate_models.py のようなコード生成ステップは不要）
        model = dl.models.packing_log(packing_num="AM", berry_num=24)
        dl.save_async_model(model)

        # 画像保存（非同期・auto レイヤーの task サブディレクトリへ）
        dl.save_async("pick", img_array, ".tif", "roi_rgb")

        # day直下に並列する flat / custom グループ（YAMLで定義した分だけ利用可能）
        dl.save_async_named("image_file", "producer_A", img_array, ".jpg", "img")
        dl.save_async_csv("some_schema", row, layer_name="csv_file", file_name="sample_001")

        dl.shutdown()
    """

    def __init__(
        self,
        config: DataManagerConfig | str | pathlib.Path,
        stub_path: str | pathlib.Path | None = None,
    ) -> None:
        if not isinstance(config, DataManagerConfig):
            config = DataManagerConfig(config)

        self._cfg = config
        self._dir_cfg = config.directory
        self._schema_cfg = config.schema
        self._sqlite_schema_cfg = config.sqlite_schema

        # スキーマ由来の動的モデルへ dl.models.<schema_key> でアクセスできるようにする
        self.models = ModelNamespace(self._schema_cfg)
        self.sqlite_models = ModelNamespace(self._sqlite_schema_cfg)

        # stub_path が指定されていれば、構築のたびにIDE補完用スタブを自動生成/更新する。
        # あくまで型チェッカー/IDE向けの補助ファイルであり、実行時の挙動には一切関与しない。
        if stub_path is not None:
            self._write_model_stub(stub_path)

        self._layer_paths: dict[str, pathlib.Path] = {}
        self._layer_ids: dict[str, int] = {
            layer["layer_name"]: 0 for layer in self._dir_cfg.hierarchy if layer["naming"] == "auto"
        }

        self._resolver = PathResolver(self._dir_cfg)
        self._dispatcher = StrategyDispatcher()
        self._async_queue = AsyncSaveQueue(self._dispatcher)

        # hierarchy定義の宣言順にすべてのレイヤーを初期化する。
        # auto レイヤーは親が自身より前に定義されている必要がある。
        for layer in self._dir_cfg.hierarchy:
            if layer["naming"] == "auto":
                self.init_layer(layer["layer_name"])
            else:
                self.init_group(layer["layer_name"])

    # ------------------------------------------------------------------
    # レイヤー初期化（auto: 連番ディレクトリ）
    # ------------------------------------------------------------------
    def _dated_root(self) -> pathlib.Path:
        root = pathlib.Path(self._dir_cfg.base_dir)
        today = datetime.now().strftime("%Y-%m-%d")
        dated = root / today
        dated.mkdir(parents=True, exist_ok=True)
        return dated

    def init_layer(self, layer_name: str, prefix: str | None = None) -> pathlib.Path:
        """naming="auto" レイヤーのディレクトリを新規作成する（連番付与）。"""
        if self._dir_cfg.naming_of(layer_name) != "auto":
            raise ValueError(
                f"init_layer() は naming='auto' のレイヤー専用です: '{layer_name}' は "
                f"'{self._dir_cfg.naming_of(layer_name)}'。flat/custom には init_group() を使用してください。"
            )

        prefix = prefix or layer_name
        parent = self._parent_path_for(layer_name)

        pattern = re.compile(rf"^{re.escape(prefix)}_(\d{{3,}})$")
        with _AUTO_LAYER_LOCK:
            existing_ids = [
                int(match.group(1))
                for candidate in parent.iterdir()
                if candidate.is_dir() and (match := pattern.match(candidate.name))
            ]
            next_id = max(existing_ids, default=0) + 1
            while True:
                new_path = parent / f"{prefix}_{next_id:03}"
                try:
                    new_path.mkdir()
                    break
                except FileExistsError:
                    next_id += 1
            self._layer_ids[layer_name] = next_id
        self._layer_paths[layer_name] = new_path

        for task in self._dir_cfg.tasks_for_layer(layer_name):
            (new_path / task).mkdir(exist_ok=True)

        logger.info("Layer '%s' initialized: %s", layer_name, new_path)
        return new_path

    def init_group(self, layer_name: str) -> pathlib.Path:
        """naming="flat"/"custom" レイヤーのグループルートディレクトリを作成する（冪等）。"""
        naming = self._dir_cfg.naming_of(layer_name)
        if naming not in ("flat", "custom"):
            raise ValueError(
                f"init_group() は naming='flat' または 'custom' のレイヤー専用です: "
                f"'{layer_name}' は '{naming}'。auto には init_layer() を使用してください。"
            )

        if layer_name in self._layer_paths:
            return self._layer_paths[layer_name]

        parent = self._parent_path_for(layer_name)
        group_path = parent / layer_name
        group_path.mkdir(parents=True, exist_ok=True)
        self._layer_paths[layer_name] = group_path

        for task in self._dir_cfg.tasks_for_layer(layer_name):
            (group_path / task).mkdir(exist_ok=True)

        logger.info("Group '%s' initialized: %s", layer_name, group_path)
        return group_path

    def create_named_dir(self, layer_name: str, dir_name: str) -> pathlib.Path:
        """naming="custom" レイヤー配下に、ユーザー指定名のサブディレクトリを作成する（冪等）。"""
        if self._dir_cfg.naming_of(layer_name) != "custom":
            raise ValueError(f"create_named_dir() は naming='custom' のレイヤー専用です: '{layer_name}'")

        group_path = self._layer_paths.get(layer_name) or self.init_group(layer_name)
        target = group_path / sanitize_file_name(dir_name)
        target.mkdir(parents=True, exist_ok=True)
        return target

    # ------------------------------------------------------------------
    # 保存API
    # ------------------------------------------------------------------
    def save_async(self, task: str, data: Any, ext: str, name_base: str) -> SaveHandle:
        """非同期でデータを保存する（auto レイヤーの task サブディレクトリへ）。"""
        return self._async_queue.enqueue_with_path(
            lambda: self._resolver.resolve(task, name_base, ext, self._layer_paths),
            data,
        )

    def save_async_named(
        self,
        layer_name: str,
        dir_name: str,
        data: Any,
        ext: str,
        name_base: str,
    ) -> SaveHandle:
        """naming="custom" レイヤー配下のユーザー指定サブディレクトリへ非同期保存する。"""
        def resolve_path():
            target_dir = self.create_named_dir(layer_name, dir_name)
            return self._resolver.resolve_in_dir(target_dir, name_base, ext)

        return self._async_queue.enqueue_with_path(resolve_path, data)

    def save_to_named_dir(self, layer_name, dir_name, data, ext, name_base):
        warnings.warn(
            "save_to_named_dir() は非推奨です。save_async_named() を使用してください。",
            DeprecationWarning,
            stacklevel=2,
        )
        return self.save_async_named(layer_name, dir_name, data, ext, name_base)

    def resolve_save_path(self, task: str, name_base: str, ext: str) -> pathlib.Path:
        """保存先のフルパスだけを返す（保存はしない）。"""
        return self._resolver.resolve(task, name_base, ext, self._layer_paths, reserve=False)

    def save_async_csv(
        self,
        schema_key: str,
        row: dict[str, Any],
        base_path: pathlib.Path | None = None,
        layer_name: str | None = None,
        file_name: str | None = None,
    ) -> SaveHandle:
        """スキーマ定義に従ってCSVへ1行追記する（非同期）。

        保存先ディレクトリの決定優先順位:
            1. base_path が指定されていればそこへ
            2. layer_name が指定されていれば、その flat/custom グループ直下へ（未初期化なら自動init）
            3. どちらも未指定なら、hierarchy先頭の auto レイヤー直下へ（従来互換）
        """
        columns = self._schema_cfg.columns(schema_key)
        sanitized = {col: row.get(col, "") for col in columns}
        data = {"fields": columns, "row": sanitized}

        def resolve_path():
            if base_path is not None:
                base = base_path
            elif layer_name is not None:
                base = self._layer_paths.get(layer_name) or self.init_group(layer_name)
            else:
                base = self._first_auto_layer_path()
            return self._resolver.resolve_schema_csv(schema_key, base, file_name=file_name)

        return self._async_queue.enqueue_with_path(resolve_path, data)

    def save_csv_with_schema(self, schema_key, row, base_path=None, layer_name=None, file_name=None):
        warnings.warn(
            "save_csv_with_schema() は非推奨です。save_async_csv() を使用してください。",
            DeprecationWarning,
            stacklevel=2,
        )
        return self.save_async_csv(schema_key, row, base_path, layer_name, file_name)

    def save_async_sqlite(
        self,
        schema_key: str,
        row: dict[str, Any],
        base_path: pathlib.Path | None = None,
        layer_name: str | None = None,
    ) -> SaveHandle:
        schema = self._sqlite_schema_cfg.schema(schema_key)
        data = self._sqlite_schema_cfg.prepare(schema_key, row)

        def resolve_path():
            if base_path is not None:
                base = pathlib.Path(base_path)
            elif layer_name is not None:
                base = self._layer_paths.get(layer_name) or self.init_group(layer_name)
                if self._dir_cfg.naming_of(layer_name) not in ("flat", "custom"):
                    raise ValueError("layer_name にはflatまたはcustomレイヤーを指定してください。")
            else:
                base = self._first_auto_layer_path()
            return base / schema["database"]

        return self._async_queue.enqueue_with_path(resolve_path, data)

    def save_async_sqlite_model(
        self,
        model: Any,
        base_path: pathlib.Path | None = None,
        layer_name: str | None = None,
    ) -> SaveHandle:
        schema_key = self._sqlite_schema_cfg.schema_key_for_model(model)
        row = dict(object.__getattribute__(model, "_sqlite_values"))
        return self.save_async_sqlite(schema_key, row, base_path, layer_name)

    def save_async_model(
        self,
        model: BaseLogModel,
        base_path: pathlib.Path | None = None,
        layer_name: str | None = None,
        file_name: str | None = None,
    ) -> SaveHandle:
        """動的生成モデルのインスタンスを、対応するスキーマでCSVへ非同期保存する。

        schema_key はモデルクラス名から正規表現で推測するのではなく、
        SchemaConfig に記録されたクラス <-> schema_key の対応表から直接引く。
        """
        schema_key = self._schema_cfg.schema_key_for_model(model)

        # 直近の auto レイヤー（末尾）へ log_name を自動補完する（従来互換）
        last_auto_path = self._last_auto_layer_path()
        if last_auto_path and hasattr(model, "log_name") and not model.log_name:
            model.log_name = str(last_auto_path)

        data_dict = model.to_dict()
        return self.save_async_csv(schema_key, data_dict, base_path=base_path, layer_name=layer_name, file_name=file_name)

    def save_async_schema_log(self, model, base_path=None, layer_name=None, file_name=None):
        warnings.warn(
            "save_async_schema_log() は非推奨です。save_async_model() を使用してください。",
            DeprecationWarning,
            stacklevel=2,
        )
        return self.save_async_model(model, base_path, layer_name, file_name)

    def register_strategy(self, predicate: Callable[[Any], bool], strategy: SaveStrategy) -> None:
        """新しい SaveStrategy を登録する（OCP拡張口）。"""
        self._dispatcher.register(predicate, strategy)

    def shutdown(self, timeout: float | None = None) -> list[SaveResult]:
        """登録済み保存要求の全結果を返し、バックグラウンドワーカーを停止する。"""
        results = self._async_queue.shutdown(timeout=timeout)
        logger.info("[DataLayer] shutdown complete")
        return results

    # ------------------------------------------------------------------
    # プロパティ / アクセサ
    # ------------------------------------------------------------------
    def layer_path(self, layer_name: str) -> pathlib.Path | None:
        """任意レイヤー（auto/flat/custom問わず）の現在のパスを返す。未初期化なら None。"""
        return self._layer_paths.get(layer_name)

    def layer_id(self, layer_name: str) -> int:
        """auto レイヤーの現在の連番を返す（flat/customは常に0）。"""
        return self._layer_ids.get(layer_name, 0)

    # ------------------------------------------------------------------
    # 内部ヘルパー
    # ------------------------------------------------------------------
    def _parent_path_for(self, layer_name: str) -> pathlib.Path:
        parent_name = self._dir_cfg.parent_of(layer_name)
        if parent_name is None:
            return self._dated_root()
        parent = self._layer_paths.get(parent_name)
        if parent is None:
            raise RuntimeError(f"親レイヤー '{parent_name}' が未初期化です。先に初期化を行ってください。")
        return parent

    def _auto_layer_names_in_order(self) -> list[str]:
        return [layer["layer_name"] for layer in self._dir_cfg.hierarchy if layer["naming"] == "auto"]

    def _first_auto_layer_path(self) -> pathlib.Path:
        names = self._auto_layer_names_in_order()
        if not names or self._layer_paths.get(names[0]) is None:
            raise RuntimeError(
                "保存先が指定されておらず、auto レイヤーも定義されていません。"
                " layer_name または base_path を指定してください。"
            )
        return self._layer_paths[names[0]]

    def _last_auto_layer_path(self) -> pathlib.Path | None:
        names = self._auto_layer_names_in_order()
        if not names:
            return None
        return self._layer_paths.get(names[-1])

    def _write_model_stub(self, stub_path: str | pathlib.Path) -> None:
        """IDE補完用スタブを書き出す（失敗しても本体の動作には影響させない）。"""
        try:
            from .stubgen import generate_stub_from_schemas

            content = generate_stub_from_schemas(
                self._schema_cfg.raw_schemas(),
                sqlite_schemas=self._sqlite_schema_cfg._schemas,
            )
            out_path = pathlib.Path(stub_path)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(content, encoding="utf-8")
            logger.info("Model stub written: %s", out_path)
        except Exception as exc:
            logger.warning("[DataLayer] スタブ生成に失敗しました（実行には影響しません）: %s", exc)
