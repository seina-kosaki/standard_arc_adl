import json
import sqlite3
from importlib.metadata import distribution
from pathlib import Path

import async_data_layer
import yaml

from async_data_layer import DataLayer


def test_packaged_sqlite_save(tmp_path):
    package_path = Path(async_data_layer.__file__).resolve()
    installed = distribution("async-data-layer")
    assert Path(installed.locate_file("async_data_layer/__init__.py")).resolve() == package_path
    assert installed.version == async_data_layer.__version__

    example = Path(__file__).resolve().parents[1] / "examples" / "sqlite_check.yaml"
    config = yaml.safe_load(example.read_text(encoding="utf-8"))
    config["directories"]["base_dir"] = str(tmp_path)
    config_path = tmp_path / "settings.yaml"
    config_path.write_text(yaml.safe_dump(config, allow_unicode=True), encoding="utf-8")

    layer = DataLayer(config_path, stub_path=tmp_path / "models_stub.py")
    try:
        payload = {"score": 0.97, "bbox": [1, 2, 3, 4]}
        dictionary = layer.save_async_sqlite(
            "inference_result", {"product_name": "辞書", "inference": payload},
        )
        model = layer.sqlite_models.inference_result(product_name="モデル", inference=payload)
        dynamic = layer.save_async_sqlite_model(model)
        summary = layer.save_async_sqlite(
            "inference_summary",
            {"product_name": "集計", "total_count": 2, "probabilities": {"ripe": 0.97}},
        )
        assert all(handle.wait(10).succeeded for handle in (dictionary, dynamic, summary))
        assert dictionary.path == dynamic.path == summary.path
        with sqlite3.connect(dictionary.path) as connection:
            rows = connection.execute('SELECT product_name, inference FROM "推論結果" ORDER BY id').fetchall()
            summary_row = connection.execute('SELECT total_count FROM "推論集計"').fetchone()
        assert [row[0] for row in rows] == ["辞書", "モデル"]
        assert all(json.loads(row[1]) == payload for row in rows)
        assert summary_row == (2,)
        assert "class SQLiteModels:" in (tmp_path / "models_stub.py").read_text(encoding="utf-8")
    finally:
        layer.shutdown()
