# async-data-layer

YAML を1つ書くだけで、以下がまとめて手に入る軽量フレームワークです。

- 階層的なディレクトリ管理（連番の `auto` レイヤーと、day直下に並列する `flat`/`custom` レイヤー）
- スキーマ定義（`csv_schemas`）から **コード生成なしで** dataclass を動的構築
- 保存処理の非同期化（バックグラウンドスレッドでの書き込み）
- 保存形式の拡張ポイント（`SaveStrategy` を足すだけで新フォーマット対応）

## なぜコード生成をやめたか

旧構成では `generate_models.py` が YAML から `log_models.py` を書き出し、
さらに手動でバリデーション用の辞書を書き足す必要がありました。
YAMLを直した後にモデル定義を直し忘れる、という不整合が構造的に起こり得る設計でした。

本パッケージは `DataLayer(yaml_path)` を作った瞬間に `dataclasses.make_dataclass()` で
モデルをメモリ上に構築します。モデルは常にYAMLそのものから生成されるため、
両者がズレることは原理上あり得ません。`dl.models.<schema_key>` でアクセスできます。

## インストール

```bash
uv sync                    # 開発環境を構築
uv add async-data-layer    # パッケージとして利用する場合
uv add "async-data-layer[cv]"      # ndarray画像保存(OpenCV)を使う場合
uv add "async-data-layer[pillow]"  # PIL画像を使う場合
uv add "async-data-layer[pandas]"  # pandas.DataFrame保存を使う場合
uv add "async-data-layer[open3d]"  # Open3D PointCloud保存を使う場合
```

ローカル checkout を開発用に使う場合は、リポジトリのルートで `uv sync` を実行します。
本体の必須依存は PyYAML だけです。画像・DataFrame・点群の保存機能はオプション依存です。
`example_strawberry.py` は ndarray 画像を保存するため、OpenCV の extra を指定して実行します。
`uv run` は指定された依存構成に同期するため、extra は実行コマンドにも必要です。

```bash
uv run --extra cv python examples/example_strawberry.py
```

## 使い方

```python
from async_data_layer import DataLayer, LogContext

dl = DataLayer("save_data.yaml")

# YAMLのcsv_schemasから動的構築されたモデルへアクセス（コード生成不要）
tracker = LogContext.get_model(dl.models.packing_log)
tracker.set("packing_num", "AM")
model = tracker.build_model(berry_num=24)
handle = dl.save_async_model(model)

# day直下に並列するグループ（YAMLで naming: flat/custom として定義したもの）
image_handle = dl.save_async_named("image_file", "producer_A", img_array, ".jpg", "img")
csv_handle = dl.save_async_csv("some_schema", row, layer_name="csv_file", file_name="sample_001")

# 個別結果の確認が必要な場合
result = handle.wait(timeout=5)

# 終了時は1回の呼び出しで全保存結果を受け取り、ワーカーを停止
results = dl.shutdown()
failures = [result for result in results if not result.succeeded]
```

### API の使い分け

| 目的 | API | 保存先 |
| --- | --- | --- |
| YAML のスキーマからモデルを作る | `dl.models.<schema_key>` | `save_async_model()` と組み合わせる |
| auto レイヤーのタスクへ任意データを保存する | `save_async(task, data, ext, name_base)` | YAML の `tasks` に対応するディレクトリ |
| custom レイヤーの任意サブディレクトリへ保存する | `save_async_named(layer, dir_name, data, ext, name_base)` | 指定したサブディレクトリ |
| スキーマ付きCSVへ辞書を追記する | `save_async_csv(schema, row, ...)` | `base_path` または `layer_name` |
| 保存先だけ確認する | `resolve_save_path(task, name_base, ext)` | 実ファイルは作成しない |

すべての保存APIは共通の `SaveHandle` を返します。1件の完了を確認する場合は
`handle.wait(timeout=None)` を使い、通常の終了時は `shutdown()` の戻り値から全件の
`SaveResult` を確認してください。保存要求の登録前に判明する不正は同期例外となり、
ワーカー内の保存失敗は `SaveResult.error` から確認できます。
旧名 `save_to_named_dir`、`save_csv_with_schema`、`save_async_schema_log` は
非推奨の互換エイリアスです。

`examples/` に、いちごパッキングロボットを模した動作例があります。

```bash
uv run --extra cv python examples/example_strawberry.py
```

テストは実データを作らず、一時ディレクトリ上で公開APIの契約を検証します。

```bash
uv run pytest -q
```

## save_data.yaml の構造

```yaml
directories:
  base_dir: "./logs"
  hierarchy:
    - layer_name: "section"
      naming: "auto"        # 連番ディレクトリ（例: section_001）。省略時のデフォルト
      tasks: ["pick", "inspect"]
    - layer_name: "pack"
      naming: "auto"
      parent: "section"      # 親レイヤー名。auto は省略時「直前のautoレイヤー」に連鎖
      tasks: ["pack", "pack_eval"]
    - layer_name: "csv_file"
      naming: "flat"         # day直下に固定名で1回作成。直下にファイルのみ
    - layer_name: "image_file"
      naming: "custom"       # day直下に固定名で1回作成。配下に任意名のサブディレクトリを複数持てる

csv_schemas:
  packing_log:
    columns:
      day: { type: "str", default: "TODAY_FACTORY" }   # BaseLogModel側で共通定義済み
      log_name: { type: "str", default: "" }             # 同上
      packing_num: { type: "str", default: "" }
      berry_num: { type: "int", default: 0 }
```

`day` / `log_name` は `BaseLogModel` で共通定義されるため、モデル生成時は自動的にスキップされます
（CSVの列としては引き続き出力されます）。

## IDE補完（型スタブ）について

`dl.models.packing_log` のように動的に生やした属性は、Pythonの実行自体は正しくても
IDE/型チェッカーには見えません（`setattr()`で足した属性は静的解析の対象外のため）。

これを解消するため、YAMLから**補完専用のスタブファイル**を生成するコマンドを用意しています。

```bash
python -m async_data_layer.stubgen save_data.yaml -o models_stub.py
# もしくは pip install 後: async-data-layer-stubgen save_data.yaml -o models_stub.py
```

生成された `models_stub.py` は `typing.cast()` と組み合わせて使います。

```python
from typing import cast
from async_data_layer import DataLayer, LogContext
from .models_stub import Models

dl = DataLayer("save_data.yaml")
models = cast(Models, dl.models)          # ここから先、補完が効く

tracker = LogContext.get_model(models.packing_log)  # packing_log にハイライト/補完が付く
```

**重要**: `models_stub.py` は型チェッカー/IDEのためだけのファイルで、実行時の挙動には
一切関与しません（`DataLayer`は常にYAMLから動的にモデルを構築します）。
そのためYAMLを変更してもスタブの再生成を忘れるだけでは**プログラムは壊れません**
（補完の精度が落ちるだけです）。気付いたときに上記コマンドで再生成してください。

## スタブの自動生成（初回から）

毎回手動でコマンドを打たなくても、`DataLayer`に`stub_path`を渡すだけで、
構築のたびにスタブを自動生成/更新できます（初回、まだファイルが無い状態からでもOK）。

```python
from pathlib import Path
from typing import TYPE_CHECKING, cast

from async_data_layer import DataLayer, LogContext

if TYPE_CHECKING:
    # 型チェッカー/IDEだけがこの分岐を読む。初回実行時にファイルが無くてもエラーにならない。
    from models_stub import Models
else:
    Models = object  # 実行時はcast()が何もしないので、ダミーで十分

dl = DataLayer("save_data.yaml", stub_path="models_stub.py")  # ここで初回生成される
models = cast(Models, dl.models)
```

`stub_path`を省略すれば従来通りスタブは生成されません（完全に任意機能です）。
書き込みに失敗した場合もログ警告を出すだけで、`DataLayer`本体の動作は継続します。
