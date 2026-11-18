"""任意の（動的生成含む）dataclassモデルに対応する、汎用ログトラッカー。"""

from __future__ import annotations

import dataclasses
from typing import Any, Generic, Type, TypeVar

T = TypeVar("T")


class LogBuilder(Generic[T]):
    """任意のdataclassモデルに対応する、汎用動的ログトラッカー。"""

    def __init__(self, model_class: Type[T]) -> None:
        self._model_class = model_class
        self._data: dict[str, Any] = {}

    def reset(self) -> None:
        """保持しているデータをすべてクリアする。"""
        self._data.clear()

    def increment(self, field: str, value: int = 1) -> None:
        """モデルに存在するフィールドであれば、動的にカウントアップする。"""
        if field in self._model_class.__dataclass_fields__:
            self._data[field] = self._data.get(field, 0) + value
        else:
            raise AttributeError(f"'{field}' は {self._model_class.__name__} に存在しないフィールドです。")

    def set(self, field: str, value: Any) -> None:
        """値を直接セットする。"""
        if field in self._model_class.__dataclass_fields__:
            self._data[field] = value
        else:
            raise AttributeError(f"'{field}' は {self._model_class.__name__} に存在しないフィールドです。")

    def get(self, field: str) -> Any:
        """モデルの内部データを取得する。"""
        if field not in self._model_class.__dataclass_fields__:
            raise AttributeError(f"'{field}' は {self._model_class.__name__} に存在しないフィールドです。")

        if field in self._data:
            return self._data[field]

        field_def = self._model_class.__dataclass_fields__[field]
        if not isinstance(field_def.default, dataclasses._MISSING_TYPE):
            return field_def.default
        elif not isinstance(field_def.default_factory, dataclasses._MISSING_TYPE):
            return field_def.default_factory()

        return None

    def build_model(self, **kwargs) -> T:
        """最終数値を反映し、対象のdataclassモデルインスタンスを安全に組み立てる。"""
        for k, v in kwargs.items():
            self.set(k, v)

        model_fields = self._model_class.__dataclass_fields__
        init_args = {}

        for field_name, field_def in model_fields.items():
            if field_name in self._data:
                init_args[field_name] = self._data[field_name]
            else:
                if not isinstance(field_def.default, dataclasses._MISSING_TYPE):
                    init_args[field_name] = field_def.default
                elif not isinstance(field_def.default_factory, dataclasses._MISSING_TYPE):
                    init_args[field_name] = field_def.default_factory()

        return self._model_class(**init_args)


class LogContext:
    """アプリケーション全体のログ状態（トラッカー）を保持・一元管理するシングルトンマネージャー。"""

    _instance = None
    _model: dict[tuple[str, str | None], LogBuilder] = {}

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    @classmethod
    def get_model(cls, model_class: Type[T], identifier: str | None = None) -> LogBuilder[T]:
        """指定されたモデル型を取得する（存在しなければ動的に自動生成）。"""
        key = (model_class.__name__, identifier)
        if key not in cls._model:
            cls._model[key] = LogBuilder(model_class)
        return cls._model[key]

    @classmethod
    def reset_model(cls, model_class: Type[T], identifier: str | None = None) -> None:
        """特定のトラッカーのみをピンポイントでクリアする。"""
        key = (model_class.__name__, identifier)
        if key in cls._model:
            cls._model[key].reset()

    @classmethod
    def reset_all(cls) -> None:
        """登録されているすべてのモデルデータをクリアする。"""
        for tracker in cls._model.values():
            tracker.reset()
