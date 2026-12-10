"""SQLiteスキーマの検証、動的モデル、保存処理。"""

from __future__ import annotations

import json
import math
import pathlib
import re
import sqlite3
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from .strategies import SaveStrategy

_SQL_TYPES = {"integer": "INTEGER", "real": "REAL", "text": "TEXT", "blob": "BLOB", "json": "TEXT"}
_MISSING = object()
_INVALID_DEFAULT = object()
_SQL_TOKENS = re.compile(
    r"""'(?:''|[^'])*'|"(?:\"\"|[^"])*"|`(?:``|[^`])*`|\[[^\]]*\]|--[^\n]*|/\*.*?\*/|[A-Za-z_][A-Za-z_0-9]*""",
    re.DOTALL,
)


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _identifier(name: Any, context: str) -> str:
    if not isinstance(name, str) or not name or "\x00" in name:
        raise ValueError(f"{context}: 名前は空でない文字列で、NULを含めないでください。")
    return name


def _sqlite_name(name: str) -> str:
    return name.translate(str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz"))


def _check_value(column: str, meta: dict, value: Any) -> Any:
    if value is None:
        if not meta["nullable"]:
            raise ValueError(f"列 '{column}': NULLは指定できません。")
        return None
    kind = meta["type"]
    valid = {
        "integer": lambda v: isinstance(v, int) and not isinstance(v, bool) and -(2**63) <= v < 2**63,
        "real": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
        "text": lambda v: isinstance(v, str),
        "blob": lambda v: isinstance(v, bytes),
        "json": lambda v: isinstance(v, (dict, list)),
    }[kind](value)
    if not valid:
        raise ValueError(f"列 '{column}': {kind} に対応する値を指定してください。")
    if kind == "real":
        try:
            if not math.isfinite(value):
                raise ValueError(f"列 '{column}': 有限の数値を指定してください。")
            value = float(value)
        except OverflowError as exc:
            raise ValueError(f"列 '{column}': 数値が範囲外です。") from exc
    if meta["auto_datetime"] and (not re.fullmatch(r"[0-9]{12}", value)):
        raise ValueError(f"列 '{column}': 日時は12桁の数字文字列で指定してください。")
    if kind == "json":
        try:
            return json.dumps(value, ensure_ascii=False, allow_nan=False)
        except (ValueError, TypeError, OverflowError, RecursionError) as exc:
            raise ValueError(f"列 '{column}': JSONに変換できない値です。") from exc
    return value


class SQLiteSchemaConfig:
    def __init__(self, raw: dict) -> None:
        if not isinstance(raw, dict):
            raise ValueError("sqlite_schemas: マッピングを指定してください。")
        self._schemas = {}
        self._models = {}
        for key, schema in raw.items():
            _identifier(key, "sqlite_schemas")
            if not isinstance(schema, dict):
                raise ValueError(f"sqlite_schemas.{key}: マッピングを指定してください。")
            database = _identifier(schema.get("database"), f"sqlite_schemas.{key}.database")
            if database in {".", ".."} or any(ch in database for ch in '\\/:*?"<>|') or any(
                ord(ch) < 32 for ch in database
            ) or database.endswith((" ", ".")):
                raise ValueError(f"sqlite_schemas.{key}.database: パスを含まないファイル名を指定してください。")
            table = _identifier(schema.get("table"), f"sqlite_schemas.{key}.table")
            if _sqlite_name(table).startswith("sqlite_"):
                raise ValueError(f"sqlite_schemas.{key}.table: SQLite予約名は指定できません。")
            columns = schema.get("columns")
            if not isinstance(columns, dict) or not columns:
                raise ValueError(f"sqlite_schemas.{key}.columns: 列を1つ以上指定してください。")
            checked = {}
            names = set()
            primary_count = 0
            for name, source in columns.items():
                _identifier(name, f"sqlite_schemas.{key}.columns")
                if _sqlite_name(name) in names:
                    raise ValueError(f"sqlite_schemas.{key}.columns: 列名 '{name}' が重複しています。")
                names.add(_sqlite_name(name))
                if (
                    not isinstance(source, dict)
                    or not isinstance(source.get("type"), str)
                    or source["type"] not in _SQL_TYPES
                ):
                    raise ValueError(f"sqlite_schemas.{key}.columns.{name}: 有効なtypeを指定してください。")
                meta = dict(source)
                for flag in ("nullable", "primary_key", "autoincrement", "auto_datetime"):
                    meta.setdefault(flag, False)
                    if not isinstance(meta[flag], bool):
                        raise ValueError(f"sqlite_schemas.{key}.columns.{name}.{flag}: 真偽値を指定してください。")
                primary_count += int(meta["primary_key"])
                if meta["primary_key"] and meta["nullable"]:
                    raise ValueError(f"列 '{name}': 主キーはNULL不可にしてください。")
                if meta["autoincrement"] and not (meta["primary_key"] and meta["type"] == "integer"):
                    raise ValueError(f"列 '{name}': 自動採番はinteger主キーにのみ指定できます。")
                if meta["auto_datetime"] and (meta["type"] != "text" or "default" in meta):
                    raise ValueError(f"列 '{name}': 日時自動設定はdefaultのないtext列に指定してください。")
                if "default" in meta:
                    if meta["type"] in ("blob", "json"):
                        raise ValueError(f"列 '{name}': blobとjsonの既定値は指定できません。")
                    _check_value(name, meta, meta["default"])
                checked[name] = meta
            if primary_count > 1:
                raise ValueError(f"sqlite_schemas.{key}: 主キーは1列までです。")
            self._schemas[key] = {"database": database, "table": table, "columns": checked}
            self._models[key] = self._build_model(key, checked)

    def schema_names(self):
        return list(self._schemas)

    def model_class(self, key):
        return self._models[key]

    def schema(self, key):
        if key not in self._schemas:
            raise KeyError(f"sqlite_schemas に '{key}' が定義されていません。")
        return self._schemas[key]

    def schema_key_for_model(self, model):
        for key, model_class in self._models.items():
            if type(model) is model_class:
                return key
        raise TypeError("SQLiteの動的モデルを指定してください。")

    @staticmethod
    def _build_model(key, columns):
        def init(self, **values):
            extra = values.keys() - columns.keys()
            if extra:
                raise ValueError(f"未定義の列があります: {sorted(extra)}")
            for name, meta in columns.items():
                if name not in values and not (
                    meta["autoincrement"] or meta["auto_datetime"] or "default" in meta or meta["nullable"]
                ):
                    raise TypeError(f"必須列 '{name}' を指定してください。")
            object.__setattr__(self, "_sqlite_values", dict(values))

        def getattr_(self, name):
            values = object.__getattribute__(self, "_sqlite_values")
            if name in values:
                return values[name]
            raise AttributeError(name)

        def setattr_(self, name, value):
            if name not in columns:
                raise AttributeError(f"未定義の列です: {name}")
            object.__getattribute__(self, "_sqlite_values")[name] = value

        return type(f"SQLite_{key}_Model", (), {
            "__init__": init, "__getattr__": getattr_, "__setattr__": setattr_,
        })

    def prepare(self, key, row):
        schema = self.schema(key)
        if not isinstance(row, dict):
            raise TypeError("SQLiteの行データは辞書で指定してください。")
        columns = schema["columns"]
        extra = row.keys() - columns.keys()
        if extra:
            raise ValueError("SQLiteの行データに未定義の列があります。")
        values = {}
        timestamp = datetime.now().strftime("%y%m%d%H%M%S")
        for name, meta in columns.items():
            value = row.get(name, _MISSING)
            if value is _MISSING:
                if meta["autoincrement"]:
                    continue
                if meta["auto_datetime"]:
                    value = timestamp
                elif "default" in meta:
                    value = meta["default"]
                elif meta["nullable"]:
                    value = None
                else:
                    raise ValueError(f"必須列 '{name}' を指定してください。")
            values[name] = _check_value(name, meta, value)
        return SQLiteSaveRequest(schema, values)


class SQLiteSaveRequest:
    def __init__(self, schema, values):
        self.schema = schema
        self.values = values


def _sql_default(value):
    if value is None:
        return "NULL"
    if isinstance(value, str):
        return "'" + value.replace("'", "''") + "'"
    return repr(value)


def _normal_default(expression):
    if expression is None:
        return _MISSING
    expression = expression.strip()
    while expression.startswith("(") and expression.endswith(")"):
        expression = expression[1:-1].strip()
    if expression.upper() == "NULL":
        return None
    if len(expression) >= 2 and expression[0] == expression[-1] == "'":
        return expression[1:-1].replace("''", "'")
    try:
        return Decimal(expression)
    except InvalidOperation:
        return _INVALID_DEFAULT


def _affinity(declared):
    name = declared.upper()
    if "INT" in name:
        return "INTEGER"
    if any(part in name for part in ("CHAR", "CLOB", "TEXT")):
        return "TEXT"
    if "BLOB" in name or not name:
        return "BLOB"
    if any(part in name for part in ("REAL", "FLOA", "DOUB")):
        return "REAL"
    return "NUMERIC"


class SQLiteStrategy(SaveStrategy):
    def save(self, path: pathlib.Path, data: SQLiteSaveRequest) -> None:
        schema = data.schema
        columns = schema["columns"]
        table = _quote(schema["table"])
        connection = sqlite3.connect(path)
        try:
            connection.execute("BEGIN")
            existing = connection.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ? COLLATE NOCASE",
                (schema["table"],),
            ).fetchone()
            if existing is None:
                definitions = []
                for name, meta in columns.items():
                    definition = f"{_quote(name)} {_SQL_TYPES[meta['type']]}"
                    if meta["primary_key"]:
                        definition += " PRIMARY KEY"
                    if meta["autoincrement"]:
                        definition += " AUTOINCREMENT"
                    if not meta["nullable"]:
                        definition += " NOT NULL"
                    if "default" in meta:
                        definition += " DEFAULT " + _sql_default(meta["default"])
                    definitions.append(definition)
                connection.execute(f"CREATE TABLE {table} ({', '.join(definitions)})")
            else:
                self._validate_table(connection, schema, existing[0])
            if data.values:
                names = ", ".join(_quote(name) for name in data.values)
                placeholders = ", ".join("?" for _ in data.values)
                connection.execute(f"INSERT INTO {table} ({names}) VALUES ({placeholders})", tuple(data.values.values()))
            else:
                connection.execute(f"INSERT INTO {table} DEFAULT VALUES")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def _validate_table(connection, schema, create_sql):
        columns = schema["columns"]
        found = connection.execute(f"PRAGMA table_xinfo({_quote(schema['table'])})").fetchall()
        if len(found) != len(columns):
            raise ValueError("既存テーブルの列がSQLiteスキーマと一致しません。")
        existing = {_sqlite_name(row[1]): row for row in found}
        tokens = _SQL_TOKENS.findall(create_sql or "")
        has_autoincrement = any(token.upper() == "AUTOINCREMENT" for token in tokens)
        has_primary_index = any(
            row[3] == "pk"
            for row in connection.execute(f"PRAGMA index_list({_quote(schema['table'])})")
        )
        for name, meta in columns.items():
            row = existing.get(_sqlite_name(name))
            if row is None:
                raise ValueError("既存テーブルの列がSQLiteスキーマと一致しません。")
            _, _, declared, notnull, default, primary, hidden = row
            integer_primary = bool(primary) and declared.upper().strip() == "INTEGER" and not has_primary_index
            actual_notnull = bool(notnull) or integer_primary
            expected_default = meta.get("default", _MISSING)
            actual_default = _normal_default(default)
            if isinstance(expected_default, (int, float)):
                expected_default = Decimal(str(expected_default))
            if (
                hidden
                or _affinity(declared) != _SQL_TYPES[meta["type"]]
                or actual_notnull == meta["nullable"]
                or bool(primary) != meta["primary_key"]
                or (bool(primary) and has_autoincrement) != meta["autoincrement"]
                or actual_default != expected_default
            ):
                raise ValueError(f"既存テーブルの列 '{name}' がSQLiteスキーマと一致しません。")
