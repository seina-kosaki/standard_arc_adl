"""async_data_layer の機能を直接実行して確認するスクリプト。"""

import importlib
import logging
import os
import re
import sys
import time
import warnings
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXAMPLES_DIR = Path(__file__).resolve().parent
YAML_PATH = EXAMPLES_DIR / "functional_check.yaml"
OUTPUT_DIR = PROJECT_ROOT / "examples" / "functional_check_output"
sys.path.insert(0, str(PROJECT_ROOT / "src"))
os.chdir(PROJECT_ROOT)
logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

from async_data_layer import DataLayer, LogContext, SaveStrategy  # noqa: E402

_failures = 0
_EXPECTED_LOG_FIELDS = 3
_EXPECTED_ALIAS_WARNINGS = 3


def _check(label, action):
    try:
        detail = action()
    except (
        AssertionError,
        AttributeError,
        ImportError,
        KeyError,
        OSError,
        RuntimeError,
        TypeError,
        ValueError,
    ) as exc:
        _report_failure(label, exc)
        return None
    logging.info("[成功] %s%s", label, f": {detail}" if detail else "")
    return detail


def _report_failure(label, exc):
    global _failures
    _failures += 1
    logging.error("[失敗] %s: %s: %s", label, type(exc).__name__, exc)


def _require(condition, message):
    if not condition:
        raise AssertionError(message)


def _expect_exception(exception_type, action):
    try:
        action()
    except exception_type as exc:
        return f"{exception_type.__name__} を確認 ({exc})"
    raise AssertionError(f"{exception_type.__name__} が発生しませんでした")


def _load_optional(module_name, package_name, label):
    global _failures
    try:
        module = importlib.import_module(module_name)
    except (ImportError, OSError) as exc:
        _failures += 1
        logging.error(
            "[失敗] %sの依存 %s を利用できません: %s",
            label,
            package_name,
            type(exc).__name__,
        )
        if package_name == "numpy":
            logging.error(
                "        pyproject.toml の開発依存に宣言済みです。"
                "uv sync で環境へ導入してください。"
            )
        else:
            logging.error(
                "        pyproject.toml の依存に宣言済みです。"
                "uv sync で環境へ導入してください。"
            )
        return None
    logging.info("[成功] %sの依存を読み込みました: %s", label, package_name)
    return module


class _Payload:
    def __init__(self, value):
        self.value = value


class _TextStrategy(SaveStrategy):
    def __init__(self, text):
        self.text = text

    def save(self, path, data):
        path.write_text(self.text, encoding="utf-8")


class _SlowPayload:
    pass


class _SlowStrategy(SaveStrategy):
    def save(self, path, data):
        time.sleep(0.15)
        path.write_text("完了", encoding="utf-8")


def _record_handle(handles, handle):
    handles.append(handle)
    return handle


def _test_timeout_and_closed_queue():
    layer = DataLayer(YAML_PATH)
    handles = []
    try:
        layer.register_strategy(lambda data: isinstance(data, _SlowPayload), _SlowStrategy())
        handle = _record_handle(
            handles, layer.save_async("nested", _SlowPayload(), ".txt", "slow")
        )
        _check(
            "shutdown timeout の例外経路",
            lambda: _expect_exception(TimeoutError, lambda: layer.shutdown(timeout=0)),
        )
        _check(
            "終了開始後の保存登録拒否",
            lambda: _expect_exception(
                RuntimeError,
                lambda: layer.save_async("nested", _SlowPayload(), ".txt", "rejected"),
            ),
        )
        results = layer.shutdown(timeout=5)
        _check(
            "shutdown 再実行と非同期結果",
            lambda: (
                _require(len(results) == 1 and results[0].succeeded, "保存結果が成功ではありません"),
                _require(layer.shutdown() == results, "再実行結果が一致しません"),
                _require(handle.wait(timeout=1) == results[0], "SaveHandle と shutdown 結果が不一致です"),
                str(handle.path),
            )[-1],
        )
    except (
        AssertionError,
        AttributeError,
        KeyError,
        OSError,
        RuntimeError,
        TimeoutError,
        TypeError,
        ValueError,
    ) as exc:
        _report_failure("終了処理の確認", exc)
    finally:
        try:
            layer.shutdown(timeout=5)
        except (RuntimeError, TimeoutError) as exc:
            _report_failure("タイムアウト用 DataLayer の終了", exc)


def main():
    global _failures
    logging.info("async_data_layer 機能確認")
    logging.info("設定ファイル: %s", YAML_PATH)
    logging.info("出力先: %s", OUTPUT_DIR)
    logging.info("HALCON: 使用しません")

    numpy = _load_optional("numpy", "numpy", "OpenCV ndarray画像")
    cv2 = _load_optional("cv2", "opencv-python", "OpenCV ndarray画像")
    pil_image = _load_optional("PIL.Image", "Pillow", "PIL画像")
    pandas = _load_optional("pandas", "pandas", "DataFrame")
    open3d = _load_optional("open3d", "open3d", "点群")
    _check(
        "HALCON を import していないこと",
        lambda: _require(
            not any(name.lower().startswith("halcon") for name in sys.modules),
            "HALCON モジュールが読み込まれています",
        ) or "未 import",
    )

    layer = None
    handles = []
    expected_failure_paths = set()
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    try:
        layer = DataLayer(YAML_PATH, stub_path=OUTPUT_DIR / "generated" / "models_stub.py")
        layer.register_strategy(
            lambda data: isinstance(data, _Payload), _TextStrategy("保存成功")
        )
        _check(
            "YAMLからのDataLayer構築とスタブ生成",
            lambda: _require(
                (OUTPUT_DIR / "generated" / "models_stub.py").is_file(),
                "スタブが出力されていません",
            ) or f"スタブ: {OUTPUT_DIR / 'generated' / 'models_stub.py'}",
        )
        _check(
            "auto/flat/custom階層とauto親子関係",
            lambda: (
                _require(layer.layer_path("batch") is not None, "batch auto がありません"),
                _require(layer.layer_path("sample").parent == layer.layer_path("batch"), "auto親子関係が不正です"),
                _require(layer.layer_path("flat_csv").name == "flat_csv", "flatレイヤーが不正です"),
                _require(layer.layer_path("custom_assets").name == "custom_assets", "customレイヤーが不正です"),
                f"batch={layer.layer_path('batch')} / sample={layer.layer_path('sample')}",
            )[-1],
        )

        _check(
            "LogContext・動的モデル・CSVスキーマ",
            lambda: _check_log_model(layer, run_id, handles),
        )
        _check(
            "パス解決・連番・安全化",
            lambda: _check_paths(layer, run_id, handles),
        )
        _check(
            "カスタムstrategyと登録優先順位",
            lambda: _check_custom_strategy(layer, run_id, handles),
        )
        _check(
            "不正入力の例外経路",
            lambda: _check_invalid_inputs(layer),
        )

        if numpy is not None and cv2 is not None:
            _check(
                "OpenCV ndarray画像保存",
                lambda: _check_ndarray(layer, numpy, cv2, run_id, handles),
            )
        if pil_image is not None:
            _check("PIL画像保存", lambda: _check_pil(layer, pil_image, run_id, handles))
        if pandas is not None:
            _check("pandas DataFrame CSV保存", lambda: _check_dataframe(layer, pandas, run_id, handles))
        if open3d is not None:
            _check(
                "Open3D点群PLY保存",
                lambda: _check_point_cloud(layer, open3d, numpy, run_id, handles),
            )

        _check(
            "非対応データ型の非同期失敗結果",
            lambda: _check_unknown_type(layer, handles, expected_failure_paths),
        )
        _check("非推奨API alias の互換性", lambda: _check_aliases(layer, run_id, handles))
    finally:
        if layer is not None:
            try:
                results = layer.shutdown(timeout=30)
                _check(
                    "非同期SaveHandleとshutdown結果",
                    lambda: _verify_shutdown(layer, handles, results, expected_failure_paths),
                )
            except (OSError, RuntimeError, TimeoutError, ValueError) as exc:
                _report_failure("DataLayer shutdown", exc)

    _test_timeout_and_closed_queue()
    logging.info("出力先 (再実行ごとに日付・連番・実行IDで分離): %s", OUTPUT_DIR)
    if _failures:
        logging.error("確認結果: 失敗 %s 件。成功扱いにはしていません。", _failures)
        return 1
    logging.info("確認結果: すべて成功しました。")
    return 0


def _check_log_model(layer, run_id, handles):
    model_class = layer.models.inspection
    LogContext.reset_model(model_class, f"functional_{run_id}")
    tracker = LogContext.get_model(model_class, f"functional_{run_id}")
    tracker.set("operator", "機能確認")
    tracker.increment("item_count", 3)
    _require(tracker.get("item_count") == _EXPECTED_LOG_FIELDS, "LogContext のカウント値が不正です")
    model = tracker.build_model(weight=12.5)
    _require(
        model.operator == "機能確認" and model.item_count == _EXPECTED_LOG_FIELDS,
        "モデル値が不正です",
    )
    handle = _record_handle(
        handles,
        layer.save_async_model(
            model, layer_name="flat_csv", file_name=f"model_{run_id}"
        ),
    )
    csv_handle = _record_handle(
        handles,
        layer.save_async_csv(
            "inspection",
            {"operator": "直接CSV", "item_count": 2, "weight": 4.5},
            layer_name="flat_csv",
            file_name=f"schema_{run_id}",
        ),
    )
    return f"model CSV: {handle.path}; schema CSV: {csv_handle.path}"


def _check_paths(layer, run_id, handles):
    resolved = layer.resolve_save_path("images", "preview", ".png")
    _require(resolved.parent == layer.layer_path("batch") / "images", "auto taskのパスが不正です")
    safe_dir = layer.create_named_dir("custom_assets", "../bad")
    _require(safe_dir.parent == layer.layer_path("custom_assets"), "ディレクトリが出力先外へ逸脱しました")
    _require(safe_dir.name == ".._bad", "ディレクトリ名が期待どおり安全化されません")
    first = _record_handle(
        handles,
        layer.save_async_named("custom_assets", f"run_{run_id}", _Payload("1"), ".txt", "numbered"),
    )
    second = _record_handle(
        handles,
        layer.save_async_named("custom_assets", f"run_{run_id}", _Payload("2"), ".txt", "numbered"),
    )
    first_number = int(re.search(r"_(\d+)\.txt$", first.path.name).group(1))
    second_number = int(re.search(r"_(\d+)\.txt$", second.path.name).group(1))
    _require(second_number == first_number + 1, "連番が連続していません")
    traversal = _record_handle(
        handles, layer.save_async("images", _Payload("safe"), ".txt", "../unsafe")
    )
    _require(traversal.path.parent == layer.layer_path("batch") / "images", "ファイル名が出力先外へ逸脱しました")
    _require(traversal.path.name.startswith(".._unsafe_"), "ファイル名が安全化されません")
    return f"連番={first.path.name}, {second.path.name}; 安全化={safe_dir.name}"


def _check_custom_strategy(layer, run_id, handles):
    layer.register_strategy(lambda data: isinstance(data, _Payload), _TextStrategy("先に登録"))
    layer.register_strategy(lambda data: isinstance(data, _Payload), _TextStrategy("優先"))
    handle = _record_handle(
        handles, layer.save_async("records", _Payload("payload"), ".txt", f"priority_{run_id}")
    )
    result = handle.wait(timeout=10)
    _require(result.succeeded, f"カスタムstrategy保存失敗: {result.error}")
    _require(handle.path.read_text(encoding="utf-8") == "優先", "後から登録したstrategyが優先されません")
    return str(handle.path)


def _check_invalid_inputs(layer):
    outcomes = [
        _expect_exception(ValueError, lambda: layer.resolve_save_path("images", "bad", "png")),
        _expect_exception(ValueError, lambda: layer.resolve_save_path("images", "bad", ".jpg.png")),
        _expect_exception(KeyError, lambda: layer.resolve_save_path("undefined", "bad", ".txt")),
        _expect_exception(KeyError, lambda: layer.save_async_csv("undefined", {})),
        _expect_exception(ValueError, lambda: layer.create_named_dir("custom_assets", "")),
        _expect_exception(ValueError, lambda: layer.create_named_dir("flat_csv", "wrong-layer")),
        _expect_exception(AttributeError, lambda: LogContext.get_model(layer.models.inspection).set("missing", 1)),
    ]
    return " / ".join(outcomes)


def _check_ndarray(layer, numpy, cv2, run_id, handles):
    data = numpy.zeros((8, 8, 3), dtype=numpy.uint8)
    handle = _record_handle(
        handles,
        layer.save_async("images", data, ".png", f"ndarray_{run_id}"),
    )
    result = handle.wait(timeout=20)
    _require(result.succeeded and handle.path.is_file(), f"ndarray画像保存失敗: {result.error}")
    _require(cv2.imread(str(handle.path)) is not None, "OpenCVで保存画像を読み戻せません")
    return str(handle.path)


def _check_pil(layer, image_module, run_id, handles):
    image = image_module.new("RGB", (8, 8), color=(40, 100, 180))
    handle = _record_handle(
        handles,
        layer.save_async_named("custom_assets", f"run_{run_id}", image, ".png", "pil"),
    )
    result = handle.wait(timeout=20)
    _require(result.succeeded and handle.path.is_file(), f"PIL画像保存失敗: {result.error}")
    return str(handle.path)


def _check_dataframe(layer, pandas, run_id, handles):
    frame = pandas.DataFrame({"name": ["機能確認"], "value": [7]})
    handle = _record_handle(
        handles,
        layer.save_async_named("custom_assets", f"run_{run_id}", frame, ".csv", "dataframe"),
    )
    result = handle.wait(timeout=20)
    _require(result.succeeded and "value" in handle.path.read_text(encoding="utf-8-sig"), "DataFrame CSVが不正です")
    return str(handle.path)


def _check_point_cloud(layer, open3d, numpy, run_id, handles):
    cloud = open3d.geometry.PointCloud()
    if numpy is not None:
        cloud.points = open3d.utility.Vector3dVector(numpy.array([[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]]))
    handle = _record_handle(
        handles,
        layer.save_async_named("custom_assets", f"run_{run_id}", cloud, ".ply", "pointcloud"),
    )
    result = handle.wait(timeout=30)
    _require(result.succeeded and handle.path.is_file(), f"Open3D点群保存失敗: {result.error}")
    return str(handle.path)


def _check_unknown_type(layer, handles, expected_failure_paths):
    handle = _record_handle(handles, layer.save_async("records", object(), ".dat", "unknown"))
    expected_failure_paths.add(handle.path)
    result = handle.wait(timeout=10)
    _require(not result.succeeded and isinstance(result.error, TypeError), "非対応型が失敗結果になりません")
    return f"失敗を明示: {type(result.error).__name__}"


def _check_aliases(layer, run_id, handles):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", DeprecationWarning)
        named = _record_handle(
            handles,
            layer.save_to_named_dir("custom_assets", f"run_{run_id}", _Payload("alias"), ".txt", "alias"),
        )
        csv_handle = _record_handle(
            handles,
            layer.save_csv_with_schema(
                "inspection",
                {"operator": "alias", "item_count": 1},
                layer_name="flat_csv",
                file_name=f"alias_csv_{run_id}",
            ),
        )
        model_handle = _record_handle(
            handles,
            layer.save_async_schema_log(
                layer.models.inspection(operator="alias"),
                layer_name="flat_csv",
                file_name=f"alias_model_{run_id}",
            ),
        )
    _require(len(caught) == _EXPECTED_ALIAS_WARNINGS, "非推奨APIの警告数が不正です")
    return f"alias保存登録: {named.path}, {csv_handle.path}, {model_handle.path}"


def _verify_shutdown(layer, handles, results, expected_failures):
    _require(len(results) == len(handles), "shutdown結果数とSaveHandle数が不一致です")
    for result in results:
        if result.path in expected_failures:
            _require(not result.succeeded and isinstance(result.error, TypeError), "想定した失敗結果が不正です")
        else:
            _require(result.succeeded, f"保存失敗: {result.path} ({result.error})")
    _require(layer.shutdown() == results, "shutdown再実行の結果が一致しません")
    return f"{len(results)}件を返却 (想定済み失敗 {len(expected_failures)} 件を含む)"


if __name__ == "__main__":
    raise SystemExit(main())
