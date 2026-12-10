"""SQLiteへの保存と、別接続からの読み取りを確認する。"""

import json
import logging
import sqlite3
import sys
from pathlib import Path
from uuid import uuid4

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = Path(__file__).with_name("sqlite_check.yaml")
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from async_data_layer import DataLayer  # noqa: E402

logger = logging.getLogger(__name__)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False

    product = f"いちご_{uuid4().hex}"
    inference = {"score": 0.97, "bbox": [120, 45, 260, 210]}
    probabilities = {"ripe": 0.97, "unripe": 0.03}
    layer = DataLayer(CONFIG_PATH)
    try:
        # 省略時はセッション用のautoレイヤーへ保存する。
        result_handle = layer.save_async_sqlite(
            "inference_result",
            {
                "product_name": product,
                "image_path": "images/sample.jpg",
                "inference": inference,
            },
        )
        summary_handle = layer.save_async_sqlite(
            "inference_summary",
            {"product_name": product, "total_count": 1, "probabilities": probabilities},
        )

        model = layer.sqlite_models.inference_result(
            product_name=product,
            count=2,
            inference=inference,
        )
        shared_handle = layer.save_async_sqlite_model(model, layer_name="shared")

        results = [handle.wait(timeout=10) for handle in (result_handle, summary_handle, shared_handle)]
        for result in results:
            if not result.succeeded:
                raise RuntimeError("SQLiteへの保存に失敗しました。") from result.error

        session_db = results[0].path
        shared_db = results[2].path
        if results[1].path != session_db or session_db == shared_db:
            raise RuntimeError("DBの保存先が想定と一致しません。")

        # 保存成功後に別接続から読み取る。画像自体は保存しない。
        with sqlite3.connect(session_db) as connection:
            row = connection.execute(
                'SELECT id, work_time, count, image_path, inference FROM "推論結果" WHERE product_name = ?',
                (product,),
            ).fetchone()
            summary = connection.execute(
                'SELECT total_count, probabilities FROM "推論集計" WHERE product_name = ?',
                (product,),
            ).fetchone()
        if (
            row is None
            or not isinstance(row[0], int)
            or len(row[1]) != 12
            or not row[1].isdigit()
            or row[2:4] != (0, "images/sample.jpg")
            or json.loads(row[4]) != inference
            or summary is None
            or summary[0] != 1
            or json.loads(summary[1]) != probabilities
        ):
            raise RuntimeError("セッション用DBの保存内容が想定と一致しません。")

        with sqlite3.connect(shared_db) as connection:
            shared_row = connection.execute(
                'SELECT count, image_path, inference FROM "推論結果" WHERE product_name = ?',
                (product,),
            ).fetchone()
        if shared_row is None or shared_row[:2] != (2, None) or json.loads(shared_row[2]) != inference:
            raise RuntimeError("共有DBの保存内容が想定と一致しません。")

        logger.info("SQLite動作確認: 成功")
        logger.info("セッション用DB: %s", session_db.resolve())
        logger.info("共有DB: %s", shared_db.resolve())
        logger.info("辞書・動的モデルの保存と、別接続からの読み取りを確認しました。")
    finally:
        layer.shutdown()


if __name__ == "__main__":
    main()
