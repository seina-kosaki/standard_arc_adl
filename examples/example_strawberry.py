"""
async_data_layer の使用例。

ポイント:
  - generate_models.py のようなコード生成ステップは一切ない
  - CONFIG_ROOT のような固有パス定数にも依存しない（yaml_path はこのファイルが直接渡す）
  - dl.models.<schema_key> で、YAMLから動的構築されたモデルクラスにアクセスする
    - save_data.yaml の auto / flat / custom レイヤーをすべて使用する
    - cv オプションで、custom レイヤー配下へダミー画像も保存する
"""

import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from async_data_layer import DataLayer, LogContext

if TYPE_CHECKING:
    # 型チェッカー/IDEだけがこの分岐を読む。初回実行時にファイルがまだ無くてもエラーにならない。
    from models_stub import Models
else:
    # 実行時はスタブの中身を一切参照しない (cast() は実行時には何もしないため、これで問題ない)。
    Models = object

YAML_PATH = Path(__file__).resolve().parent / "save_data.yaml"


def _dummy_image(red: int, green: int, blue: int) -> Any:
    """指定色で塗りつぶした、OpenCV保存用のダミー画像を作る。"""
    return np.full((64, 64, 3), (blue, green, red), dtype=np.uint8)


def main() -> None:
    """save_data.yaml の全レイヤーとスキーマを使った保存例を実行する。"""
    # stub_path を渡すと、YAML のスキーマからIDE補完用スタブを生成できる。
    stub_path = Path(__file__).resolve().parent / "models_stub.py"
    dl = DataLayer(YAML_PATH, stub_path=stub_path)
    models = cast(Models, dl.models)  # ここから先、models.<schema_key> に補完が効く

    try:
        # auto: section_001 を作り、その配下の tasks に保存する。
        # auto レイヤーは連番ディレクトリを作り、親を省略すると直前のautoへ連結される。
        dl.save_async("recognize_container", _dummy_image(220, 80, 80), ".jpg", "container")
        dl.save_async("pick", _dummy_image(80, 180, 80), ".jpg", "strawberry")
        dl.save_async("inspect", _dummy_image(80, 80, 220), ".jpg", "inspection")

        # auto: pack_001 は section_001 の配下に作られる。
        dl.save_async("pack", _dummy_image(220, 180, 60), ".jpg", "pack")
        dl.save_async("pack_eval", _dummy_image(180, 60, 220), ".jpg", "pack_eval")

        # csv_schemas: YAMLから動的生成したモデルをCSVへ保存する。
        packing_tracker = LogContext.get_model(models.packing_log)
        packing_tracker.set("packing_num", "AM")
        packing_tracker.increment("berry_num", 24)
        packing_model = packing_tracker.build_model(pack_weight=165.2)
        dl.save_async_model(packing_model)

        # 2. 別のスキーマも同じ手順で保存できる。
        container_tracker = LogContext.get_model(models.container_log)
        container_tracker.set("producer_name", "鈴木農園")
        container_tracker.set("container_id", "1")
        container_model = container_tracker.build_model(init_count=60)
        dl.save_async_model(container_model)

        # flat: day直下に固定名のグループを作り、CSVを直接置く。
        dl.save_async_csv(
            "test_log",
            {"producer_name": "鈴木農園", "A": 1, "B": 2, "C": 0, "D": 0, "E": 0},
            layer_name="csv_file",
            file_name="test_log",
        )

        # custom: day直下に image_file を作り、その下に任意名のグループを作る。
        # custom は producer ごとの画像を分ける用途に向いている。
        # OpenCVのWindows実装が画像パスの日本語を扱えない環境があるため、
        # 画像ディレクトリ名はASCIIにする。CSVの日本語データはそのまま保存できる。
        producer_a_dir = dl.create_named_dir("image_file", "producer_A")
        producer_b_dir = dl.create_named_dir("image_file", "producer_B")
        dl.save_async_named(
            "image_file",
            "producer_A",
            _dummy_image(220, 80, 80),
            ".jpg",
            "img",
        )
        # 連番はキュー登録時に予約されるため、続けて登録できる。
        dl.save_async_named(
            "image_file",
            "producer_A",
            _dummy_image(80, 180, 80),
            ".jpg",
            "img",
        )
        dl.save_async_named(
            "image_file",
            "producer_B",
            _dummy_image(80, 80, 220),
            ".jpg",
            "img",
        )

        # customレイヤーのルートへCSVを置く。producerディレクトリの中ではない。
        dl.save_async_csv(
            "image_8class",
            {"A": 1, "B": 2, "C": 2, "D": 2, "E": 2},
            layer_name="image_file",
            file_name="image_8class",
        )

        # flat: whole も day 直下の固定グループで、集計CSVを置く用途に使う。
        dl.save_async_csv(
            "group_8class",
            {"A": 1, "B": 2, "C": 2, "D": 2, "E": 2},
            layer_name="whole",
        )

        print(f"保存先: {dl.layer_path('whole').parent}")
        print(f"auto section: {dl.layer_path('section')}")
        print(f"auto pack: {dl.layer_path('pack')}")
        print(f"custom producer A: {producer_a_dir}")
        print(f"custom producer B: {producer_b_dir}")
    finally:
        # 例外が発生してもワーカースレッドを停止する。
        results = dl.shutdown()
        failures = [result for result in results if not result.succeeded]
        if failures:
            print(f"保存失敗: {len(failures)} 件")


if __name__ == "__main__":
    main()
