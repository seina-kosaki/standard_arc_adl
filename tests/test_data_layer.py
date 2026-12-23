import builtins
import logging
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest

from async_data_layer import DataLayer, DataManagerConfig, SaveHandle, SaveResult, SaveStrategy


class Payload:
    def __init__(self, value="saved"):
        self.value = value


class PayloadStrategy(SaveStrategy):
    def __init__(self, delay=0):
        self.delay = delay

    def save(self, path, data):
        if self.delay:
            time.sleep(self.delay)
        path.write_text(data.value, encoding="utf-8")


class PriorityStrategy(SaveStrategy):
    def save(self, path, data):
        path.write_text("priority", encoding="utf-8")


def make_layer(tmp_path, *, delay=0):
    config = DataManagerConfig.from_dict({
        "directories": {
            "base_dir": str(tmp_path),
            "hierarchy": [
                {"layer_name": "auto", "naming": "auto", "tasks": ["task"]},
                {"layer_name": "custom", "naming": "custom"},
                {"layer_name": "flat", "naming": "flat"},
            ],
        },
        "csv_schemas": {
            "sample": {
                "columns": {
                    "day": {"type": "str", "default": ""},
                    "value": {"type": "int", "default": 0},
                },
            },
        },
    })
    layer = DataLayer(config)
    layer.register_strategy(lambda data: isinstance(data, Payload), PayloadStrategy(delay))
    return layer


def test_all_save_apis_return_common_handle_and_shutdown_results(tmp_path):
    layer = make_layer(tmp_path)
    handles = [
        layer.save_async("task", Payload(), ".dat", "auto"),
        layer.save_async_named("custom", "named", Payload(), ".dat", "named"),
        layer.save_async_csv("sample", {"value": 4}),
        layer.save_async_model(layer.models.sample(value=5)),
    ]

    assert all(isinstance(handle, SaveHandle) for handle in handles)
    assert all(handle.wait(timeout=2).succeeded for handle in handles)
    results = layer.shutdown()
    assert len(results) == 4
    assert all(isinstance(result, SaveResult) and result.succeeded for result in results)
    assert layer.shutdown() == results
    with pytest.raises(RuntimeError):
        layer.save_async("task", Payload(), ".dat", "late")


def test_save_failure_is_exposed_and_invalid_paths_raise_synchronously(tmp_path):
    layer = make_layer(tmp_path)
    failed = layer.save_async("task", object(), ".dat", "unknown")
    result = failed.wait(timeout=2)
    assert not result.succeeded
    assert isinstance(result.error, TypeError)

    with pytest.raises(ValueError):
        layer.save_async("task", Payload(), "dat", "bad")
    with pytest.raises(ValueError):
        layer.save_async("task", Payload(), ".jpg.png", "bad")
    safe_name = layer.save_async("task", Payload(), ".dat", "../bad")
    assert safe_name.path.parent == layer.layer_path("auto") / "task"
    assert safe_name.path.name == ".._bad_001.dat"
    safe_name.wait(timeout=2)
    layer.shutdown()


def test_file_numbers_are_reserved_between_layers_in_same_process(tmp_path):
    first = make_layer(tmp_path)
    second = make_layer(tmp_path)
    one = first.save_async_named("custom", "shared", Payload(), ".dat", "item")
    two = second.save_async_named("custom", "shared", Payload(), ".dat", "item")
    assert one.path.name == "item_001.dat"
    assert two.path.name == "item_002.dat"
    first.shutdown()
    second.shutdown()


def test_concurrent_file_number_reservations_are_unique(tmp_path):
    layer = make_layer(tmp_path)
    with ThreadPoolExecutor(max_workers=8) as executor:
        handles = list(executor.map(
            lambda _: layer.save_async_named("custom", "shared", Payload(), ".dat", "item"),
            range(20),
        ))
    assert len({handle.path for handle in handles}) == 20
    results = layer.shutdown()
    assert all(result.succeeded for result in results)


def test_auto_layer_uses_maximum_existing_number(tmp_path):
    from datetime import datetime

    dated = tmp_path / datetime.now().strftime("%Y-%m-%d")
    dated.mkdir(parents=True)
    (dated / "auto_002").mkdir()
    (dated / "auto_009").mkdir()
    layer = make_layer(tmp_path)
    assert layer.layer_path("auto").name == "auto_010"
    layer.shutdown()


def test_shutdown_timeout_can_be_retried_and_returns_all_results(tmp_path):
    layer = make_layer(tmp_path, delay=0.15)
    handle = layer.save_async("task", Payload(), ".dat", "slow")
    with pytest.raises(TimeoutError):
        layer.shutdown(timeout=0)
    with pytest.raises(RuntimeError):
        layer.save_async("task", Payload(), ".dat", "rejected")
    results = layer.shutdown(timeout=2)
    assert results == [handle.wait()]
    assert results[0].succeeded


def test_legacy_aliases_warn_and_return_save_handles(tmp_path):
    layer = make_layer(tmp_path)
    with pytest.warns(DeprecationWarning):
        named = layer.save_to_named_dir("custom", "legacy", Payload(), ".dat", "item")
    with pytest.warns(DeprecationWarning):
        csv = layer.save_csv_with_schema("sample", {"value": 1})
    with pytest.warns(DeprecationWarning):
        model = layer.save_async_schema_log(layer.models.sample(value=2))
    assert isinstance(named, SaveHandle)
    assert isinstance(csv, SaveHandle)
    assert isinstance(model, SaveHandle)
    layer.shutdown()


def test_custom_strategy_takes_precedence(tmp_path):
    layer = make_layer(tmp_path)
    layer.register_strategy(lambda data: isinstance(data, Payload), PriorityStrategy())
    handle = layer.save_async("task", Payload(), ".dat", "priority")
    result = handle.wait(timeout=2)
    assert result.succeeded
    assert handle.path.read_text(encoding="utf-8") == "priority"
    layer.shutdown()


def test_optional_pil_strategy(tmp_path):
    image_module = pytest.importorskip("PIL.Image")
    layer = make_layer(tmp_path)
    handle = layer.save_async("task", image_module.new("RGB", (2, 2)), ".png", "image")
    result = handle.wait(timeout=2)
    assert result.succeeded
    assert handle.path.exists()
    layer.shutdown()


def test_optional_pandas_strategy(tmp_path):
    pandas = pytest.importorskip("pandas")
    layer = make_layer(tmp_path)
    handle = layer.save_async("task", pandas.DataFrame({"value": [1]}), ".csv", "table")
    result = handle.wait(timeout=2)
    assert result.succeeded
    assert "value" in handle.path.read_text(encoding="utf-8-sig")
    layer.shutdown()


def test_optional_ndarray_strategy(tmp_path):
    numpy = pytest.importorskip("numpy")
    pytest.importorskip("cv2")
    layer = make_layer(tmp_path)
    handle = layer.save_async("task", numpy.zeros((2, 2, 3), dtype=numpy.uint8), ".png", "array")
    result = handle.wait(timeout=2)
    assert result.succeeded
    assert handle.path.exists()
    layer.shutdown()


def test_missing_opencv_error_is_logged_without_install_guidance(
    tmp_path, monkeypatch, caplog
):
    real_import = builtins.__import__

    def import_without_cv2(name, *args, **kwargs):
        if name == "cv2":
            raise ModuleNotFoundError("No module named 'cv2'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", import_without_cv2)
    caplog.set_level(logging.WARNING, logger="async_data_layer.async_queue")

    layer = make_layer(tmp_path)
    result = layer.save_async(
        "task",
        np.zeros((2, 2, 3), dtype=np.uint8),
        ".png",
        "array",
    ).wait(timeout=2)

    assert not result.succeeded
    assert isinstance(result.error, ImportError)
    assert isinstance(result.error.__cause__, ModuleNotFoundError)
    assert "ImportError:" in caplog.text
    assert "opencv-python-headless" in caplog.text
    assert "uv sync --extra cv" not in caplog.text
    assert "uv run --extra cv" not in caplog.text
    assert "async-data-layer[cv]" not in caplog.text
    assert "\u5c0e\u5165\u3057\u3066\u304f\u3060\u3055\u3044" not in caplog.text
    layer.shutdown()


def test_optional_open3d_strategy(tmp_path):
    open3d = pytest.importorskip("open3d")
    points = np.array([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]])
    point_cloud = open3d.geometry.PointCloud()
    point_cloud.points = open3d.utility.Vector3dVector(points)
    layer = make_layer(tmp_path)
    handle = layer.save_async("task", point_cloud, ".ply", "pointcloud")
    result = handle.wait(timeout=2)
    assert result.succeeded
    assert handle.path.exists()
    saved = open3d.io.read_point_cloud(str(handle.path))
    np.testing.assert_allclose(np.asarray(saved.points), points)
    layer.shutdown()
