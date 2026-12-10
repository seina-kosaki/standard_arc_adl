"""YAML 設定の読み込みと、スキーマから dataclass を動的構築するモジュール。

旧実装は generate_models.py が YAML を読んで log_models.py という
Python ファイルを書き出し、それを人間が import して使う「コード生成」方式だった。
この方式には以下の問題があった:

  - YAML にスキーマを追加/変更するたびに generate_models.py を再実行し、
    さらに validate_with_yaml() 内の model_classes 辞書を手動で書き足す必要があった
    （書き忘れても検知されない = 「共通化」の意味が薄れる）。
  - 生成された log_models.py が CONFIG_ROOT という特定アプリ固有の定数に依存しており、
    YAML の配置場所を変えるとパッケージ本体の修正が必要になっていた。

本モジュールはコード生成そのものを廃止し、YAML を読み込んだ瞬間に
dataclasses.make_dataclass() でモデルをメモリ上に構築する。
モデルは常に YAML そのものから生成されるため、両者がズレることは構造的にあり得ない。
また、YAML のパスはすべて呼び出し側が明示的に渡す値だけに依存し、
特定アプリケーションのグローバル定数を一切参照しない。
"""

from __future__ import annotations

import dataclasses
import pathlib
from typing import Any, ClassVar

import yaml

from .base_model import BaseLogModel
from .sqlite_storage import SQLiteSchemaConfig

_TYPE_MAP: dict[str, type] = {"str": str, "int": int, "float": float, "bool": bool}

# BaseLogModel 側で共通定義済みのため、スキーマ定義に含まれていてもモデル生成時にスキップする
_BASE_COLUMNS = {"day", "log_name"}


class DirectoryConfig:
    """YAML の directories セクションを保持する。"""

    VALID_NAMING: ClassVar[set[str]] = {"auto", "flat", "custom"}

    def __init__(self, cfg: dict) -> None:
        self.base_dir: pathlib.Path = pathlib.Path(cfg["base_dir"])
        self.hierarchy: list[dict] = cfg["hierarchy"]
        self._by_name: dict[str, dict] = {layer["layer_name"]: layer for layer in self.hierarchy}
        self._normalize()

    def _normalize(self) -> None:
        """naming / parent が未指定の場合にデフォルトを補完する。

        - naming: 未指定なら "auto"
        - parent: 未指定かつ naming="auto" なら直前のレイヤーに連鎖。
                  naming が "flat"/"custom" の場合は未指定なら day 直下（None）とみなす。
        """
        prev_auto_name: str | None = None
        for layer in self.hierarchy:
            layer.setdefault("naming", "auto")
            if layer["naming"] not in self.VALID_NAMING:
                raise ValueError(
                    f"Unknown naming mode '{layer['naming']}' for layer '{layer['layer_name']}' "
                    f"(must be one of {sorted(self.VALID_NAMING)})"
                )
            if "parent" not in layer:
                layer["parent"] = prev_auto_name if layer["naming"] == "auto" else None
            layer.setdefault("tasks", [])

            if layer["naming"] == "auto":
                prev_auto_name = layer["layer_name"]

    def layer(self, layer_name: str) -> dict:
        if layer_name not in self._by_name:
            raise KeyError(f"Layer '{layer_name}' not found in hierarchy config")
        return self._by_name[layer_name]

    def naming_of(self, layer_name: str) -> str:
        return self.layer(layer_name)["naming"]

    def parent_of(self, layer_name: str) -> str | None:
        return self.layer(layer_name)["parent"]

    def tasks_for_layer(self, layer_name: str) -> list[str]:
        return list(self.layer(layer_name).get("tasks", []))

    def root_layers(self) -> list[str]:
        return [layer["layer_name"] for layer in self.hierarchy if layer["parent"] is None]


class SchemaConfig:
    """YAML の csv_schemas セクションを保持し、対応する dataclass を動的に構築する。

    generate_models.py + log_models.py + validate_with_yaml() が担っていた役割を
    すべてこのクラスに集約した。YAML を読み込んだ瞬間にモデルが構築されるため、
    「YAMLは変えたがモデル定義を直し忘れる」という不整合が原理的に発生しない。
    """

    def __init__(self, cfg: dict) -> None:
        self._raw = cfg
        self._columns: dict[str, list[str]] = {}
        self._model_classes: dict[str, type] = {}

        for schema_name, schema_info in cfg.items():
            columns_meta = schema_info.get("columns", {})
            self._columns[schema_name] = list(columns_meta.keys())
            self._model_classes[schema_name] = self._build_model_class(schema_name, columns_meta)

    def schema_names(self) -> list[str]:
        """定義済みの全スキーマキー一覧を返す。"""
        return list(self._columns.keys())

    def raw_schemas(self) -> dict:
        """csv_schemas セクションの生データを返す（スタブ生成など補助用途）。"""
        return self._raw

    def columns(self, schema_key: str) -> list[str]:
        """スキーマキーに対応するカラム名一覧(英語)を返す。"""
        if schema_key not in self._columns:
            raise KeyError(f"Schema '{schema_key}' not defined in csv_schemas")
        return self._columns[schema_key]

    def model_class(self, schema_key: str) -> type:
        """スキーマキーに対応する dataclass を返す（旧: log_models.py の各クラスに相当）。"""
        if schema_key not in self._model_classes:
            raise KeyError(f"Schema '{schema_key}' not defined in csv_schemas")
        return self._model_classes[schema_key]

    def schema_key_for_model(self, model: Any) -> str:
        """モデルのインスタンス/クラスから、対応する schema_key を逆引きする。

        旧実装はクラス名をアンダースコア分割する正規表現でスキーマキーを推測していたが
        （例: RoiLogModel -> roi_log）、命名規則に依存し脆かったため、
        生成時に記録した対応表を直接引く方式に変更した。
        """
        cls = model if isinstance(model, type) else type(model)
        for key, mcls in self._model_classes.items():
            if mcls is cls:
                return key
        raise KeyError(f"'{cls.__name__}' に対応するスキーマが見つかりません。動的生成モデル以外は渡せません。")

    @staticmethod
    def _class_name_for(schema_name: str) -> str:
        return "".join(part.capitalize() for part in schema_name.split("_")) + "Model"

    def _build_model_class(self, schema_name: str, columns_meta: dict) -> type:
        field_specs: list[tuple[str, type, Any]] = []
        for col_name, col_meta in columns_meta.items():
            if col_name in _BASE_COLUMNS:
                continue

            type_str = col_meta.get("type", "str")
            py_type = _TYPE_MAP.get(type_str, str)
            default = self._coerce_default(py_type, col_meta.get("default", ""))
            field_specs.append((col_name, py_type, dataclasses.field(default=default)))

        model_cls = dataclasses.make_dataclass(
            self._class_name_for(schema_name),
            field_specs,
            bases=(BaseLogModel,),
        )
        model_cls.__doc__ = f"{schema_name} 用のモデル（save_data.yaml から動的構築、手書き/コード生成不要）"
        return model_cls

    @staticmethod
    def _coerce_default(py_type: type, raw_default: Any) -> Any:
        if raw_default == "TODAY_FACTORY":
            # day 自体は BaseLogModel 側の default_factory が担当するためここには来ない想定だが、
            # 誤って day 以外に指定された場合のフォールバック
            return ""
        if py_type is bool:
            return bool(raw_default)
        try:
            return py_type(raw_default)
        except (TypeError, ValueError):
            return raw_default


class ModelNamespace:
    """schema_key を属性名として動的モデルへアクセスできる名前空間。

    例: dl.models.packing_log で PackingLog 用のモデルクラスを取得できる
        （from data_layer.log_models import PackingLogModel の代替）。
    """

    def __init__(self, schema_cfg: SchemaConfig) -> None:
        for name in schema_cfg.schema_names():
            setattr(self, name, schema_cfg.model_class(name))


class DataManagerConfig:
    """YAML ファイル全体を読み込み、各設定オブジェクトを提供する。

    どこにも固定パスを持たない。YAML の場所は呼び出し側が渡した yaml_path 引数、
    または from_dict() に渡した辞書だけに依存する。
    """

    def __init__(self, yaml_path: str | pathlib.Path) -> None:
        with open(yaml_path, encoding="utf-8") as f:
            raw = yaml.safe_load(f)
        self.directory = DirectoryConfig(raw["directories"])
        self.schema = SchemaConfig(raw.get("csv_schemas", {}))
        self.sqlite_schema = SQLiteSchemaConfig(raw.get("sqlite_schemas", {}))

    @classmethod
    def from_dict(cls, data: dict) -> DataManagerConfig:
        """辞書から直接構築する（テストや base_dir の実行時上書きに利用）。"""
        obj = object.__new__(cls)
        obj.directory = DirectoryConfig(data["directories"])
        obj.schema = SchemaConfig(data.get("csv_schemas", {}))
        obj.sqlite_schema = SQLiteSchemaConfig(data.get("sqlite_schemas", {}))
        return obj
