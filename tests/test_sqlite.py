import json
import sqlite3
from pathlib import Path

import pytest
import yaml

from async_data_layer import DataLayer, DataManagerConfig, SaveHandle


def make_config(tmp_path, schemas=None):
    return DataManagerConfig.from_dict({
        "directories": {
            "base_dir": str(tmp_path),
            "hierarchy": [
                {"layer_name": "session", "naming": "auto"},
                {"layer_name": "shared", "naming": "flat"},
            ],
        },
        "csv_schemas": {"csv": {"columns": {"name": {"type": "str"}}}},
        "sqlite_schemas": schemas if schemas is not None else {
            "result": {
                "database": "vision.db",
                "table": "推論結果",
                "columns": {
                    "id": {"type": "integer", "primary_key": True, "autoincrement": True},
                    "time": {"type": "text", "auto_datetime": True},
                    "product": {"type": "text"},
                    "count": {"type": "integer", "default": 0},
                    "score": {"type": "real", "nullable": True},
                    "image": {"type": "blob", "nullable": True},
                    "推論 結果": {"type": "json", "nullable": True},
                },
            },
            "summary": {
                "database": "vision.db",
                "table": "推論集計",
                "columns": {"count": {"type": "integer"}},
            },
            "operation": {
                "database": "operations.db",
                "table": "log",
                "columns": {"message": {"type": "text"}},
            },
        },
    })


def test_dictionary_model_and_separate_tables(tmp_path):
    layer = DataLayer(make_config(tmp_path), stub_path=tmp_path / "stub.py")
    try:
        payload = {"bbox": [1, 2, 3, 4], "score": 0.9, "class": {"実": 0.9}}
        first = layer.save_async_sqlite(
            "result", {"product": "first", "score": 10**20, "image": b"\x00", "推論 結果": payload},
            layer_name="shared",
        )
        model = layer.sqlite_models.result(product="second", time="261204100706", **{"推論 結果": [1, 2]})
        second = layer.save_async_sqlite_model(model, layer_name="shared")
        summary = layer.save_async_sqlite("summary", {"count": 2}, layer_name="shared")
        operation = layer.save_async_sqlite("operation", {"message": "done"}, layer_name="shared")
        assert all(isinstance(item, SaveHandle) for item in (first, second, summary, operation))
        assert all(item.wait(5).succeeded for item in (first, second, summary, operation))
        assert first.path == second.path == summary.path
        assert operation.path != first.path
        with sqlite3.connect(first.path) as connection:
            rows = connection.execute('SELECT id, time, product, count, score, image, "推論 結果" FROM "推論結果"').fetchall()
            assert [row[0] for row in rows] == [1, 2]
            assert len(rows[0][1]) == 12 and rows[0][1].isdigit()
            assert rows[1][1] == "261204100706"
            assert rows[0][2:6] == ("first", 0, 1e20, b"\x00")
            assert json.loads(rows[0][6]) == payload
            assert json.loads(rows[1][6]) == [1, 2]
            assert connection.execute('SELECT count FROM "推論集計"').fetchone() == (2,)
        stub = (tmp_path / "stub.py").read_text(encoding="utf-8")
        compile(stub, "stub.py", "exec")
        assert "class SQLiteModels:" in stub
        assert "推論 結果:" not in stub
    finally:
        assert all(result.succeeded for result in layer.shutdown())


def test_paths_and_csv_compatibility(tmp_path):
    layer = DataLayer(make_config(tmp_path))
    try:
        auto = layer.save_async_sqlite("summary", {"count": 1})
        explicit = layer.save_async_sqlite("summary", {"count": 2}, base_path=tmp_path / "custom", layer_name="shared")
        shared = layer.save_async_sqlite("summary", {"count": 3}, layer_name="shared")
        csv = layer.save_async_csv("csv", {"name": "ok"})
        assert auto.path == layer.layer_path("session") / "vision.db"
        assert explicit.path == tmp_path / "custom" / "vision.db"
        assert shared.path == layer.layer_path("shared") / "vision.db"
        assert all(handle.wait(5).succeeded for handle in (auto, explicit, shared, csv))
        assert "ok" in csv.path.read_text(encoding="utf-8-sig")
        with pytest.raises(ValueError):
            layer.save_async_sqlite("summary", {"count": 1}, layer_name="session")
    finally:
        layer.shutdown()


@pytest.mark.parametrize("row", [
    {},
    {"product": "x", "extra": 1},
    {"product": None},
    {"product": "x", "count": True},
    {"product": "x", "score": True},
    {"product": "x", "image": bytearray(b"1")},
    {"product": "x", "推論 結果": {"bad": object()}},
    {"product": "x", "推論 結果": [float("nan")]},
    {"product": "x", "time": "2026-12-04"},
])
def test_input_errors_are_synchronous(tmp_path, row):
    layer = DataLayer(make_config(tmp_path))
    try:
        with pytest.raises((TypeError, ValueError)):
            layer.save_async_sqlite("result", row)
        with pytest.raises(KeyError):
            layer.save_async_sqlite("unknown", {})
        with pytest.raises(TypeError):
            layer.sqlite_models.result()
    finally:
        layer.shutdown()


@pytest.mark.parametrize("columns", [
    {"id": {"type": "integer", "primary_key": True, "nullable": True}},
    {"id": {"type": "text", "primary_key": True, "autoincrement": True}},
    {"id": {"type": "json", "default": {}}},
    {"id": {"type": "text", "auto_datetime": True, "default": "x"}},
    {"id": {"type": "integer", "default": True}},
    {"id": {"type": "integer", "primary_key": True}, "other": {"type": "text", "primary_key": True}},
    {"Name": {"type": "text"}, "name": {"type": "text"}},
])
def test_invalid_config_is_rejected(tmp_path, columns):
    schemas = {"bad": {"database": "db.sqlite", "table": "test", "columns": columns}}
    with pytest.raises(ValueError):
        make_config(tmp_path, schemas)


def test_existing_schema_matching_and_failures_are_independent(tmp_path):
    layer = DataLayer(make_config(tmp_path))
    path = tmp_path / "vision.db"
    with sqlite3.connect(path) as connection:
        connection.execute('CREATE TABLE "推論集計" (count integer NOT NULL)')
        connection.execute('CREATE TABLE "推論結果" (product TEXT NOT NULL)')
        connection.execute('INSERT INTO "推論結果" VALUES (?)', ("preserved",))
    try:
        failed = layer.save_async_sqlite("result", {"product": "new"}, base_path=tmp_path)
        success = layer.save_async_sqlite("summary", {"count": 7}, base_path=tmp_path)
        assert not failed.wait(5).succeeded
        assert isinstance(failed.wait().error, ValueError)
        assert success.wait(5).succeeded
        with sqlite3.connect(path) as connection:
            assert connection.execute('SELECT * FROM "推論結果"').fetchall() == [("preserved",)]
            assert connection.execute('SELECT count FROM "推論集計"').fetchall() == [(7,)]
    finally:
        layer.shutdown()


def test_primary_key_nullability_existing_table_and_default_normalization(tmp_path):
    schemas = {"item": {
        "database": "db.sqlite", "table": "items",
        "columns": {
            "id": {"type": "text", "primary_key": True},
            "count": {"type": "integer", "default": 3},
        },
    }}
    path = tmp_path / "db.sqlite"
    with sqlite3.connect(path) as connection:
        connection.execute('CREATE TABLE items (count INTEGER NOT NULL DEFAULT (3), id TEXT PRIMARY KEY NOT NULL)')
    layer = DataLayer(make_config(tmp_path, schemas))
    try:
        assert layer.save_async_sqlite("item", {"id": "ok"}, base_path=tmp_path).wait(5).succeeded
        assert layer.save_async_sqlite("item", {"id": "ok"}, base_path=tmp_path).wait(5).succeeded is False
    finally:
        layer.shutdown()
    other = tmp_path / "other"
    other.mkdir()
    with sqlite3.connect(other / "db.sqlite") as connection:
        connection.execute('CREATE TABLE items (count INTEGER NOT NULL DEFAULT 3, id TEXT PRIMARY KEY)')
    layer = DataLayer(make_config(tmp_path, schemas))
    try:
        assert not layer.save_async_sqlite("item", {"id": "no"}, base_path=other).wait(5).succeeded
    finally:
        layer.shutdown()


def test_quoted_names_and_real_default_match(tmp_path):
    schemas = {"item": {
        "database": "db.sqlite", "table": 'select"表',
        "columns": {
            "名前 空白": {"type": "text", "default": "AUTOINCREMENT"},
            "score": {"type": "real", "default": 0.1},
        },
    }}
    layer = DataLayer(make_config(tmp_path, schemas))
    try:
        model = layer.sqlite_models.item(**{"名前 空白": "value"})
        first = layer.save_async_sqlite_model(model, base_path=tmp_path)
        second = layer.save_async_sqlite("item", {}, base_path=tmp_path)
        assert first.wait(5).succeeded
        assert second.wait(5).succeeded
        with sqlite3.connect(tmp_path / "db.sqlite") as connection:
            assert connection.execute('SELECT "名前 空白", score FROM "select""表"').fetchall() == [
                ("value", 0.1), ("AUTOINCREMENT", 0.1),
            ]
    finally:
        layer.shutdown()


def test_yaml_file_and_sqlite_primary_key_desc_nullability(tmp_path):
    schemas = {"item": {
        "database": "db.sqlite", "table": "items",
        "columns": {"id": {"type": "integer", "primary_key": True}},
    }}
    config_path = tmp_path / "settings.yaml"
    config_path.write_text(yaml.safe_dump({
        "directories": {"base_dir": str(tmp_path), "hierarchy": [{"layer_name": "run"}]},
        "sqlite_schemas": schemas,
    }), encoding="utf-8")
    with sqlite3.connect(tmp_path / "db.sqlite") as connection:
        connection.execute("CREATE TABLE items (id INTEGER PRIMARY KEY DESC)")
        connection.execute("INSERT INTO items (id) VALUES (NULL)")
    layer = DataLayer(config_path)
    try:
        result = layer.save_async_sqlite("item", {"id": 1}, base_path=tmp_path).wait(5)
        assert not result.succeeded
        assert isinstance(result.error, ValueError)
        with sqlite3.connect(tmp_path / "db.sqlite") as connection:
            assert connection.execute("SELECT id FROM items").fetchall() == [(None,)]
    finally:
        layer.shutdown()
