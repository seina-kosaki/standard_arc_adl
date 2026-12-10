# async-data-layer

`async-data-layer` は、YAMLで保存先のディレクトリ階層とスキーマを定義し、Pythonからデータを非同期保存するパッケージです。保存先の作成、連番付きファイル名の決定、スキーマに基づくCSV出力をまとめて扱えます。

SQLiteへの非同期INSERTにも対応しています。
CSVとは独立したYAML設定を使い、Python標準の`sqlite3`で保存するため依存追加は不要です。
HTTPサーバー・フロントエンドは不要で、AI開発は対象外です。

- [全体仕様・SQLite追加仕様と受け入れ条件](./docs/data-layer-spec.md)
- [公開API・外部プロジェクトとの契約](./docs/contracts/data-layer-api.md)
- [動的な利用側定義とデータ辞書](./docs/database/data-dictionary.md)

- Python 3.10 以上
- 必須依存関係: PyYAML
- wheel 配布名: `async-data-layer`
- Python の import 名: `async_data_layer`

## インストール

配布された wheel を任意の場所に配置し、利用するプロジェクトの `pyproject.toml` で wheel のパスを指定します。以下では、プロジェクト直下の `wheels/` に wheel を置く例を示します。wheel のファイル名は配布されたものに置き換えてください。

```text
my-project/
├── pyproject.toml
└── wheels/
    └── async_data_layer-<version>-<python>-<abi>-<platform>.whl
```

```toml
[project]
name = "my-project"
version = "0.1.0"
requires-python = ">=3.10"
dependencies = [
    "async-data-layer[cv]",
    "numpy<2",
]

[tool.uv.sources]
async_data_layer = { path = "./wheels/async_data_layer-<version>-<python>-<abi>-<platform>.whl" }
```

`[tool.uv.sources]` の `path` は `pyproject.toml` から wheel までの相対パス、または wheel の絶対パスです。wheel が置かれた場所に応じて指定してください。binary wheel は対応する Python バージョンとOSのものを選びます。`[project].dependencies` に書いた extra は、利用する機能に合わせて変更します。

設定後、`pyproject.toml` があるディレクトリで同期します。

```powershell
uv sync
```

### 任意依存関係

基本機能では追加依存は不要です。画像やDataFrame、点群を保存する場合は、利用する形式に合わせて extra を指定してください。

| extra | 追加パッケージ | 用途 |
| --- | --- | --- |
| `cv` | `opencv-python-headless` | `numpy.ndarray` の画像保存 |
| `pillow` | `Pillow` | `PIL.Image.Image` の保存 |
| `pandas` | `pandas` | `pandas.DataFrame` のCSV保存 |
| `open3d` | `open3d` | Open3D PointCloud のPLY保存 |

たとえばPIL画像だけを使う場合は、依存関係を `"async-data-layer[pillow]"` とします。複数の extra が必要な場合は `"async-data-layer[cv,pandas]"` のようにまとめて指定できます。

## YAML設定

`DataLayer` に設定ファイルのパスを渡すと、設定を読み込み、当日分の保存先ディレクトリを作成します。以下の設定例は [`examples/save_data.yaml`](./examples/save_data.yaml) の構成を抜粋したものです。

```yaml
directories:
  base_dir: "./logs"
  hierarchy:
    - layer_name: "section"
      naming: "auto"
      tasks: ["recognize_container", "pick", "inspect"]
    - layer_name: "pack"
      naming: "auto"
      parent: "section"
      tasks: ["pack", "pack_eval"]
    - layer_name: "csv_file"
      naming: "flat"
    - layer_name: "image_file"
      naming: "custom"

csv_schemas:
  packing_log:
    columns:
      day: { type: "str", default: "TODAY_FACTORY" }
      log_name: { type: "str", default: "" }
      packing_num: { type: "str", default: "" }
      berry_num: { type: "int", default: 0 }
      pack_weight: { type: "float", default: 0.0 }
```

### `directories`

| 項目 | 説明 |
| --- | --- |
| `base_dir` | 保存先のルートディレクトリ。日付（`YYYY-MM-DD`）のディレクトリがこの直下に作られます。 |
| `hierarchy` | 保存先レイヤーの配列。上から順に初期化されます。 |
| `layer_name` | レイヤーの名前。`tasks` による保存先指定や、各メソッドの引数に使います。 |
| `naming` | レイヤーの方式。`auto`、`flat`、`custom` のいずれか。省略時は `auto` です。 |
| `parent` | 親レイヤー名。省略した `auto` は直前に定義された `auto` レイヤーを親にし、`flat` / `custom` は日付ディレクトリ直下になります。親レイヤーは先に定義してください。 |
| `tasks` | タスク名の一覧。`save_async()` に渡したタスクの保存先になります。省略時は空です。 |

各方式の保存先は次のとおりです。

- `auto`: 連番のディレクトリ（例: `section_001`）を作ります。親を指定すれば親レイヤーの下に作成します。
- `flat`: 日付ディレクトリ（または指定した親）の直下に、レイヤー名の固定グループを作ります。
- `custom`: `flat` と同様にグループを作り、さらに `create_named_dir()` / `save_async_named()` で指定名のサブディレクトリを作れます。

たとえば上記の階層では、`section` と `pack` は日付ごとに採番され、`pack` は `section` の下に作られます。`csv_file` と `image_file` は日付ディレクトリ直下に並びます。

### `csv_schemas`

各スキーマのキー（例: `packing_log`）がモデル名および既定のCSVファイル名になります。`columns` はCSV列を宣言順に定義します。

| 項目 | 説明 |
| --- | --- |
| `type` | Python型名。`str`、`int`、`float`、`bool` を指定します。省略時は `str` です。 |
| `default` | モデル生成時の既定値。省略時は空文字列です。値は指定した型に変換されます。 |

`day` と `log_name` は全モデルに共通する項目です。スキーマに含めるとCSV列に出力されますが、モデル側では共通定義が使われます。`day` の既定値は当日、`log_name` の既定値は空文字列です。

YAMLに定義された各スキーマは `dl.models.<schema_key>` から動的生成されたモデルクラスとして利用できます。モデルの生成にコード生成コマンドは不要です。

### `sqlite_schemas`

CSVスキーマをSQLへ変換するものではなく、独立した最上位キー`sqlite_schemas`を使います。
各`schema_key`に`database`（パスを含まない必須のファイル名）、`table`（必須）、`columns`を定義します。
具体的な設定例、列型と制約は[SQLite保存契約](./docs/data-layer-spec.md#sqlite保存契約)を参照してください。
DB名・テーブル・カラムは利用側YAMLが契約となり、パッケージに固定テーブルはありません。

追加するAPIは次の2つです。既存のCSV API・設定・挙動は変更しません。

| API | 用途 |
| --- | --- |
| `save_async_sqlite(schema_key, row, base_path=None, layer_name=None)` | 辞書を対応するSQLiteテーブルへ1行INSERT |
| `save_async_sqlite_model(model, base_path=None, layer_name=None)` | `dl.sqlite_models.<schema_key>`のモデルからスキーマを判定してINSERT |

保存先は`base_path`、`layer_name`、最初のautoレイヤーの順で選び、その中の`database`へ保存します。
`stub_path`指定時はSQLiteモデルのIDEスタブも生成します。
要求登録時の入力不正は即時例外、非同期DB保存失敗は`SaveResult.error`で通知します。
`SaveResult.path`はDBファイルで、成功はcommit後です。その時点で別接続・外部プロジェクトから読み取れます。
各要求は`SaveHandle`を返し、`shutdown()`で全保存の完了を待ちます。
複数テーブルへの要求は順次処理しますが結果は独立しており、片方だけ成功しうるため一括保存ではありません。
検索・更新・削除やbatch/atomic APIは今回対象外です。

SQLiteの動作確認は、リポジトリ直下で次を実行してください。
辞書と動的モデルによる保存、および保存後の別接続からの読み取りを確認します。
設定は[`examples/sqlite_check.yaml`](./examples/sqlite_check.yaml)、
コードは[`examples/sqlite_check.py`](./examples/sqlite_check.py)です。
実行するたびにセッション用DBを新規作成し、共有DBにはデータを追加します。

```powershell
uv run --python 3.10 --no-project --with pyyaml python examples\sqlite_check.py
```

次の例では、`directories`と同じYAMLにSQLiteスキーマを追加します。

```yaml
sqlite_schemas:
  result:
    database: "vision.db"
    table: "推論結果"
    columns:
      id: {type: integer, primary_key: true, autoincrement: true}
      work_time: {type: text, auto_datetime: true}
      product: {type: text}
      inference: {type: json, nullable: true}
```

```python
from async_data_layer import DataLayer

dl = DataLayer("save_data.yaml")
try:
    model = dl.sqlite_models.result(
        product="strawberry",
        inference={"score": 0.97, "bbox": [120, 45, 260, 210]},
    )
    result = dl.save_async_sqlite_model(model).wait(timeout=5)
    if not result.succeeded:
        raise RuntimeError("SQLite保存に失敗しました") from result.error
    print(f"保存先: {result.path}")
finally:
    dl.shutdown()
```

## 基本的な使い方

```python
from pathlib import Path

import numpy as np
from async_data_layer import DataLayer, LogContext

config_path = Path("save_data.yaml")
dl = DataLayer(config_path)
image = np.zeros((32, 32, 3), dtype=np.uint8)

try:
    # YAMLのtasksに登録されたタスクへ非同期保存
    handle = dl.save_async("pick", image, ".jpg", "strawberry")

    # YAMLのcsv_schemasからモデルを作って保存
    tracker = LogContext.get_model(dl.models.packing_log)
    tracker.set("packing_num", "AM")
    tracker.increment("berry_num", 24)
    model = tracker.build_model(pack_weight=165.2)
    model_handle = dl.save_async_model(model)

    # flat/customレイヤーへスキーマ付きCSVを保存
    csv_handle = dl.save_async_csv(
        "packing_log",
        {"packing_num": "PM", "berry_num": 18, "pack_weight": 120.5},
        layer_name="csv_file",
    )

    # 個別の完了を待つ場合
    result = handle.wait(timeout=5)
    if not result.succeeded:
        print(f"保存に失敗しました: {result.error}")
finally:
    # 登録済みの保存を完了させ、ワーカーを停止する
    results = dl.shutdown()
    failures = [result for result in results if not result.succeeded]
```

上の例の `image` は利用する画像ライブラリの画像データです。`numpy.ndarray` を保存する場合は、インストール時に `cv` extra が必要です。各保存メソッドは `SaveHandle` を返し、保存処理自体はバックグラウンドワーカーで行われます。通常は終了処理で `shutdown()` を呼び、返された全結果の `succeeded` を確認してください。

## `DataLayer` のメソッド

`DataLayer(config, stub_path=None)` の `config` にはYAMLファイルのパス、または `DataManagerConfig` を渡します。コンストラクターはレイヤーを初期化し、`csv_schemas` から動的モデルを生成します。`stub_path` を指定すると、IDE補完用の型スタブを書き出します。

| メソッド | 用途・主な引数 | 戻り値・動作 |
| --- | --- | --- |
| `init_layer(layer_name, prefix=None)` | `auto` レイヤーを新しい連番ディレクトリとして初期化 | 作成した `pathlib.Path`。コンストラクターで各レイヤーは初期化済みです。 |
| `init_group(layer_name)` | `flat` / `custom` レイヤーのグループを初期化 | グループの `pathlib.Path`。すでに初期化済みなら同じパスを返します。 |
| `create_named_dir(layer_name, dir_name)` | `custom` レイヤー配下に指定名のサブディレクトリを作成 | 作成した `pathlib.Path`。 |
| `save_async(task, data, ext, name_base)` | YAMLの `tasks` に定義したタスクへ保存 | `SaveHandle`。保存先は対応するタスク用ディレクトリで、`name_base_001.ext` のように連番が付きます。 |
| `save_async_named(layer_name, dir_name, data, ext, name_base)` | `custom` レイヤーの指定サブディレクトリへ保存 | `SaveHandle`。 |
| `resolve_save_path(task, name_base, ext)` | タスク用の保存先パスを確認 | `pathlib.Path`。ファイルの保存は行いません。 |
| `save_async_csv(schema_key, row, base_path=None, layer_name=None, file_name=None)` | スキーマに従い、辞書の値をCSVへ1行追記 | `SaveHandle`。保存先は `base_path`、`layer_name`、既定の先頭 `auto` レイヤーの順で決まります。 |
| `save_async_model(model, base_path=None, layer_name=None, file_name=None)` | YAMLから生成したモデルを対応するスキーマのCSVへ保存 | `SaveHandle`。モデルのスキーマは自動判定されます。 |
| `register_strategy(predicate, strategy)` | 独自形式の保存方法を登録 | 戻り値なし。`predicate` に一致したデータを `strategy` で保存します。 |
| `shutdown(timeout=None)` | 保存待ちの処理を完了し、ワーカーを停止 | `SaveResult` のリスト。`timeout` は秒単位です。 |
| `layer_path(layer_name)` | レイヤーの現在のパスを取得 | `pathlib.Path` または未初期化の場合 `None`。 |
| `layer_id(layer_name)` | `auto` レイヤーの現在の連番を取得 | `int`。`flat` / `custom` は `0` です。 |

`save_async_csv()` の `row` は列名をキーにした辞書です。省略された列の値は空文字列になります。`file_name` を省略すると `<schema_key>.csv` を使います。`base_path` を指定すると `layer_name` より優先されます。`layer_name` を指定する場合は、YAMLで定義した `flat` または `custom` レイヤーを指定してください。省略時は先頭の `auto` レイヤーが保存先になります。`save_async_model()` も同じ保存先の指定方法を使います。

`save_async()` / `save_async_named()` の `ext` は `.jpg` のように、先頭のドットに続けて英数字で指定します。

保存形式はデータ型に応じて選択されます。標準対応形式以外を保存する場合は `register_strategy()` で独自Strategyを登録してください。保存要求の登録時に判明する不正（未定義タスクなど）はその場で例外になり、ワーカー内の保存失敗は `SaveResult.succeeded` と `SaveResult.error` で確認できます。`SaveHandle.wait()` は指定秒数内に完了しなければ `TimeoutError` を送出します。

## 使用例

全レイヤーとスキーマを使った例は [`examples/example_strawberry.py`](./examples/example_strawberry.py) を参照してください。YAMLのフルサンプルは [`examples/save_data.yaml`](./examples/save_data.yaml) にあります。