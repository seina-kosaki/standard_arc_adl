r"""examples/example_strawberry.py 相当の packaged wheel 動作確認。

pytest: uv run --project venv\test_env pytest test\test_packaged_async_data_layer.py
直接実行: uv run --project venv\test_env python test\test_packaged_async_data_layer.py
"""

import csv
import io
import logging
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import yaml  # type: ignore[import-untyped]

import async_data_layer
from async_data_layer import DataLayer, LogContext, SaveHandle

EXAMPLE_CONFIG = Path(__file__).resolve().parents[1] / "examples" / "save_data.yaml"
EXPECTED_SAVE_COUNT = 13
EXPECTED_IMAGE_SAVE_COUNT = 8


def _dummy_image(red: int, green: int, blue: int) -> Any:
    """example_strawberry.py と同様に OpenCV 保存用の画像を作る。"""
    return np.full((64, 64, 3), (blue, green, red), dtype=np.uint8)


def _assert_csv_values(path: Path, expected: dict[str, str]) -> None:
    with path.open(encoding="utf-8-sig", newline="") as file:
        row = next(csv.DictReader(file))
    for column, value in expected.items():
        assert row[column] == value, f"{path.name}: {column} が {value!r} ではありません"


def _run_example(output_dir: Path, config_path: Path) -> None:
    package_path = Path(async_data_layer.__file__).resolve()
    assert Path(sys.prefix).resolve() in package_path.parents, (
        f"仮想環境外のパッケージを読み込んでいます: {package_path}"
    )

    config = yaml.safe_load(EXAMPLE_CONFIG.read_text(encoding="utf-8"))
    config["directories"]["base_dir"] = str(output_dir)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        yaml.safe_dump(config, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )

    stub_path = output_dir / "models_stub.py"
    layer = DataLayer(config_path, stub_path=stub_path)
    handles: list[SaveHandle] = []

    try:
        # auto レイヤーのタスクへ画像を非同期保存する。
        handles.extend(
            [
                layer.save_async(
                    "recognize_container",
                    _dummy_image(220, 80, 80),
                    ".jpg",
                    "container",
                ),
                layer.save_async("pick", _dummy_image(80, 180, 80), ".jpg", "strawberry"),
                layer.save_async(
                    "inspect",
                    _dummy_image(80, 80, 220),
                    ".jpg",
                    "inspection",
                ),
                layer.save_async("pack", _dummy_image(220, 180, 60), ".jpg", "pack"),
                layer.save_async(
                    "pack_eval",
                    _dummy_image(180, 60, 220),
                    ".jpg",
                    "pack_eval",
                ),
            ]
        )

        # YAML から動的生成したモデルを LogContext で組み立てて保存する。
        packing_schema = "packing_log"
        packing_model_class = getattr(layer.models, packing_schema)
        LogContext.reset_model(packing_model_class)
        packing_tracker = LogContext.get_model(packing_model_class)
        packing_tracker.set("packing_num", "AM")
        packing_tracker.increment("berry_num", 24)
        packing_model = packing_tracker.build_model(pack_weight=165.2)
        handles.append(layer.save_async_model(packing_model))

        container_schema = "container_log"
        container_model_class = getattr(layer.models, container_schema)
        LogContext.reset_model(container_model_class)
        container_tracker = LogContext.get_model(container_model_class)
        container_tracker.set("producer_name", "鈴木農園")
        container_tracker.set("container_id", "1")
        container_model = container_tracker.build_model(init_count=60)
        handles.append(layer.save_async_model(container_model))

        # flat レイヤーへスキーマ付き CSV を保存する。
        handles.append(
            layer.save_async_csv(
                "test_log",
                {"producer_name": "鈴木農園", "A": 1, "B": 2, "C": 0, "D": 0, "E": 0},
                layer_name="csv_file",
                file_name="test_log",
            )
        )

        # custom レイヤーで producer ごとに画像を分け、同名画像を連番保存する。
        producer_a_dir = layer.create_named_dir("image_file", "producer_A")
        producer_b_dir = layer.create_named_dir("image_file", "producer_B")
        handles.extend(
            [
                layer.save_async_named(
                    "image_file",
                    "producer_A",
                    _dummy_image(220, 80, 80),
                    ".jpg",
                    "img",
                ),
                layer.save_async_named(
                    "image_file",
                    "producer_A",
                    _dummy_image(80, 180, 80),
                    ".jpg",
                    "img",
                ),
                layer.save_async_named(
                    "image_file",
                    "producer_B",
                    _dummy_image(80, 80, 220),
                    ".jpg",
                    "img",
                ),
            ]
        )
        handles.append(
            layer.save_async_csv(
                "image_8class",
                {"A": 1, "B": 2, "C": 2, "D": 2, "E": 2},
                layer_name="image_file",
                file_name="image_8class",
            )
        )

        # flat レイヤーへグループ集計 CSV を保存する。
        handles.append(
            layer.save_async_csv(
                "group_8class",
                {"A": 1, "B": 2, "C": 2, "D": 2, "E": 2},
                layer_name="whole",
            )
        )

        results = layer.shutdown()
        assert len(handles) == EXPECTED_SAVE_COUNT
        assert len(results) == EXPECTED_SAVE_COUNT
        assert all(result.succeeded for result in results), [
            f"{result.path}: {result.error}" for result in results if not result.succeeded
        ]
        assert all(handle.wait(timeout=1) in results for handle in handles)

        pack_path = layer.layer_path("pack")
        section_path = layer.layer_path("section")
        assert pack_path is not None and section_path is not None
        assert pack_path.parent == section_path
        assert producer_a_dir.is_dir()
        assert producer_b_dir.is_dir()
        assert stub_path.is_file()
        stub_content = stub_path.read_text(encoding="utf-8")
        assert "packing_log" in stub_content
        assert "container_log" in stub_content

        image_handles = [handle for handle in handles if handle.path.suffix == ".jpg"]
        assert len(image_handles) == EXPECTED_IMAGE_SAVE_COUNT
        for handle in image_handles:
            image = cv2.imread(str(handle.path))
            assert image is not None, f"OpenCV で画像を読み込めません: {handle.path}"
            assert image.shape == (64, 64, 3)

        _assert_csv_values(
            next(handle.path for handle in handles if handle.path.name == "packing_log.csv"),
            {"packing_num": "AM", "berry_num": "24", "pack_weight": "165.2"},
        )
        _assert_csv_values(
            next(handle.path for handle in handles if handle.path.name == "container_log.csv"),
            {"producer_name": "鈴木農園", "container_id": "1", "init_count": "60"},
        )
        _assert_csv_values(
            next(handle.path for handle in handles if handle.path.name == "test_log.csv"),
            {"producer_name": "鈴木農園", "A": "1", "E": "0"},
        )
        _assert_csv_values(
            next(handle.path for handle in handles if handle.path.name == "image_8class.csv"),
            {"A": "1", "B": "2", "E": "2"},
        )
        _assert_csv_values(
            next(handle.path for handle in handles if handle.path.name == "group_8class.csv"),
            {"A": "1", "B": "2", "E": "2"},
        )
    finally:
        layer.shutdown()


def test_packaged_async_data_layer(tmp_path: Path) -> None:
    """example_strawberry.py の代表的な保存処理を wheel から実行する。"""
    _run_example(tmp_path / "output", tmp_path / "save_data.yaml")


def main() -> int:
    """一時ディレクトリで example_strawberry.py 相当の処理を実行する。"""
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    if isinstance(sys.stderr, io.TextIOWrapper):
        sys.stderr.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    package_path = Path(async_data_layer.__file__).resolve()
    logging.info("利用パッケージ: %s (%s)", async_data_layer.__version__, package_path)
    try:
        run_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        output_dir = (
            Path(__file__).resolve().parents[1]
            / "logs"
            / f"packaged_example_check_{run_id}"
        )
        with tempfile.TemporaryDirectory(prefix="async_data_layer_config_") as temp_dir:
            _run_example(output_dir, Path(temp_dir) / "save_data.yaml")
        logging.info("保存先: %s", output_dir)
    except (AssertionError, OSError, RuntimeError, TimeoutError, ValueError) as exc:
        logging.exception("動作確認に失敗しました: %s", type(exc).__name__)
        return 1
    logging.info(
        "auto/flat/custom、LogContext、動的モデル、CSV、OpenCV画像保存に成功しました。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
