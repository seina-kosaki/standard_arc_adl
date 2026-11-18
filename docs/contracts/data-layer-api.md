# DataLayer 公開API契約

## 提供側

`async_data_layer`パッケージ。

提供側はYAML設定、動的モデル、ディレクトリ階層、保存Strategy、および非同期保存キューを提供する。

## 利用側

Pythonアプリケーション、実機制御モジュール、チーム配布パッケージ。

利用側は保存データと保存先指定を渡し、保存要求の完了を必要時に確認する。

## 初期化

### 入力

- `config`: `DataManagerConfig`、YAMLファイルパス、または`pathlib.Path`
- `stub_path`: 任意のモデルスタブ出力先

### 出力

- 初期化済みの`DataLayer`
- 設定階層に対応するディレクトリ
- YAMLスキーマに対応する動的モデルを`dl.models.<schema_key>`で参照可能

保存完了可能時点は保存APIごとの結果を参照する。

## 保存API

すべての保存関数名は`save_async`で始め、すべて同じ`SaveHandle`を返す。
個別に完了を待つ場合は`SaveHandle.wait()`を使う。全要求をまとめて待ち、ワーカーを停止する場合は、
最後に`shutdown()`を呼ぶ。

`SaveHandle.wait(timeout=None) -> SaveResult`は、対象要求が完了したときに共通形式の結果を返す。

### `save_async(task, data, ext, name_base)`

用途:

YAMLの`tasks`に対応するautoレイヤーへデータを保存する。

入力:

| 項目 | 型 | 必須 | 説明 |
| --- | --- | --- | --- |
| `task` | `str` | はい | YAML階層のtask名 |
| `data` | 任意 | はい | 登録済みStrategyに対応するデータ |
| `ext` | `str` | はい | 保存拡張子 |
| `name_base` | `str` | はい | 保存ファイル名の基底部分 |

出力:

保存要求の完了を参照できる`SaveHandle`。

保存可能時点:

キューへ登録された時点ではなく、ワーカーがStrategyを実行しファイル書き込みを完了した時点。

### `save_async_named(layer_name, dir_name, data, ext, name_base)`

用途:

customレイヤー配下のユーザー指定ディレクトリへ保存する。

入力:

| 項目 | 型 | 必須 | 説明 |
| --- | --- | --- | --- |
| `layer_name` | `str` | はい | namingがcustomのレイヤー名 |
| `dir_name` | `str` | はい | サブディレクトリ名 |
| `data` | 任意 | はい | 保存データ |
| `ext` | `str` | はい | 保存拡張子 |
| `name_base` | `str` | はい | 保存ファイル名の基底部分 |

出力:

保存要求の完了を参照できる`SaveHandle`。

### `save_async_csv(schema_key, row, base_path=None, layer_name=None, file_name=None)`

用途:

CSVスキーマに従って1行を追記する。

入力:

| 項目 | 型 | 必須 | 説明 |
| --- | --- | --- | --- |
| `schema_key` | `str` | はい | `csv_schemas`のキー |
| `row` | `dict[str, Any]` | はい | CSVの各カラム値 |
| `base_path` | `pathlib.Path \| None` | いいえ | 保存先ディレクトリ |
| `layer_name` | `str \| None` | いいえ | flat/customレイヤー名 |
| `file_name` | `str \| None` | いいえ | 保存ファイル名 |

出力:

保存要求の完了を参照できる`SaveHandle`。

保存先決定優先順位:

1. `base_path`
2. `layer_name`
3. 階層先頭のautoレイヤー

保存可視性:

スキーマ列のヘッダー書込みまたは行追記が完了した時点で利用側から読み取れる。

### `save_async_model(model, base_path=None, layer_name=None, file_name=None)`

用途:

YAMLから動的生成されたモデルを対応するスキーマへ保存する。

入力:

| 項目 | 型 | 必須 | 説明 |
| --- | --- | --- | --- |
| `model` | `BaseLogModel` | はい | 動的生成モデルのインスタンス |
| `base_path` | `pathlib.Path \| None` | いいえ | 保存先ディレクトリ |
| `layer_name` | `str \| None` | いいえ | flat/customレイヤー名 |
| `file_name` | `str \| None` | いいえ | 保存ファイル名 |

出力:

保存要求の完了を参照できる`SaveHandle`。

保存可視性:

対応するCSVへヘッダーまたは行の追記が完了した時点。

## Strategy登録

### 入力

- `predicate`: データ型を判定する関数
- `strategy`: `SaveStrategy`の実装

### 出力

- 以後の保存要求において、該当predicateへ最初に一致したStrategyを適用

OpenCV、PIL、pandas、Open3DなどPythonから利用する標準保存形式の連携実装は本パッケージに含む。
外部ライブラリは該当形式を使う場合にのみ必要となる。
HALCON連携は本パッケージに含めず、利用側が独自Strategyとして実装・登録する。

旧名`save_to_named_dir`、`save_csv_with_schema`、`save_async_schema_log`は互換エイリアスとして提供し、
新しい名前への移行を促す非推奨APIとする。各エイリアスも`SaveHandle`を返す。

## 完了と終了

個別の保存要求については次のAPIを利用できる。

- `SaveHandle.wait(timeout=None)`: 1件の保存完了を確認する。

終了時は`shutdown(timeout=None) -> list[SaveResult]`を1回呼ぶ。この関数は新規要求を拒否し、
登録済みの保存要求をすべて完了させ、全結果を返してからワーカーを停止する。
`wait_all_saved()`は公開しない。

`timeout`を省略すると全要求の完了まで待つ。指定時間を超えた場合は`TimeoutError`を発生させ、
オブジェクトは終了処理中として新規要求を拒否する。再度`shutdown()`を呼ぶと終了を待機する。
正常終了後の再呼び出しは結果全件を返し、追加の副作用を起こさない。
終了後に保存関数を呼ぶと`RuntimeError`を発生させる。

ファイルが利用側へ読み取り可能になる時点は、各保存処理の完了後とする。
