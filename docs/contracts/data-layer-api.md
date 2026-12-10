# DataLayer 公開API契約

## 提供側

`async_data_layer`パッケージ（provider、PythonライブラリAPI）。

提供側はYAML設定、動的モデル、ディレクトリ階層、保存Strategy、および非同期保存キューを提供する。

## 利用側

Pythonアプリケーション、実機制御モジュール、チーム配布パッケージ（consumer）。
SQLiteを直接読む外部プロジェクトもconsumerに含む。

利用側は保存データと保存先指定を渡し、保存要求の完了を必要時に確認する。

## 初期化

### 入力

- `config`: `DataManagerConfig`、YAMLファイルパス、または`pathlib.Path`
- `stub_path`: 任意のモデルスタブ出力先

### 出力

- 初期化済みの`DataLayer`
- 設定階層に対応するディレクトリ
- CSVスキーマに対応する動的モデルを`dl.models.<schema_key>`で参照可能
- SQLiteスキーマに対応する動的モデルを`dl.sqlite_models.<schema_key>`で参照可能
- `stub_path`指定時はSQLiteモデルも含むIDEスタブ。Python属性名として書けない列はスタブに含めない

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

### `save_async_sqlite(schema_key, row, base_path=None, layer_name=None)`

用途:

CSVとは独立した`sqlite_schemas`の定義に従い、SQLiteへ1行INSERTする。
SQLは提供側が生成し、利用側はSQL文を渡さない。

入力:

| 項目 | 型 | 必須 | 説明 |
| --- | --- | --- | --- |
| `schema_key` | `str` | はい | `sqlite_schemas`のキー。実際のテーブル名とは別 |
| `row` | `dict[str, Any]` | はい | 利用側YAMLで定義した列名と値 |
| `base_path` | `pathlib.Path \| None` | いいえ | DB保存先ディレクトリ。最優先 |
| `layer_name` | `str \| None` | いいえ | flat/customレイヤー名。`base_path`未指定時に使用 |

出力・保存可視性:

要求ごとの`SaveHandle`。`SaveResult.path`はDBファイルのパス。
成功はcommit後であり、その時点で別接続・外部プロジェクトから読み取れる。
保存先指定を省略すると最初のautoレイヤーを使う。
DB名はYAMLの`database`、表名は`table`から決まり、未作成なら提供側が作成する。

列型・省略値の扱い・日時自動設定は[SQLite保存契約](../data-layer-spec.md#sqlite保存契約)を参照する。
列名はYAMLの列名のまま辞書のキーとして指定できる。モデル生成時も、
Pythonのキーワード引数として直接書けない列名は`model(**{"列 名": 値})`形式で指定できる。
主キー列は`nullable: false`のみ許可する。

### `save_async_sqlite_model(model, base_path=None, layer_name=None)`

用途:

SQLite動的モデルからスキーマを判定し、対応するテーブルへ1行INSERTする。

入力:

| 項目 | 型 | 必須 | 説明 |
| --- | --- | --- | --- |
| `model` | SQLite動的モデルのインスタンス | はい | `dl.sqlite_models.<schema_key>`で得たクラスのインスタンス |
| `base_path` | `pathlib.Path \| None` | いいえ | DB保存先ディレクトリ。最優先 |
| `layer_name` | `str \| None` | いいえ | flat/customレイヤー名。`base_path`未指定時に使用 |

出力・保存可視性:

`save_async_sqlite`と同じ`SaveHandle`、DBファイルの結果パス、およびcommit後の読み取り可能時点。
保存先の優先順位と列値の扱いも同じとする。

## 外部プロジェクトからのSQLite直接読み取り

- providerへの入力は利用側のYAML定義と行データ、出力は選択した保存先のDBとcommit済みの行。
- 直接読み取りconsumerへの入力はDBファイルとそのDBを定義する利用側YAML、
  出力はconsumer自身のSQLite接続で読み取った行。
- `database`と`table`、カラム名・型・必須性・既定値・制約は動的な利用側YAMLに依存する。
  本パッケージに固定のDB名・テーブル定義はない。テーブルカラム詳細は各利用側YAMLを契約とする。
- データ辞書の位置づけは[データ辞書](../database/data-dictionary.md)を参照する。
  仕様中の設定例は固定スキーマではない。
- 同じ保存先ディレクトリと`database`を共有する複数スキーマは同じDBの別テーブルとなる。
  同じファイル名でも保存先が異なれば別DBとなる。
- `json`はSQLiteの`TEXT`にJSON文字列で保存する。画像パスは`text`の文字列として保存する。
- 要求登録やキュー待機の段階ではなく、成功結果が得られるcommit後に外部から読み取れる。
- 複数テーブルへの保存は別々の要求として順次処理する。各ハンドルと結果は独立し、
  一括トランザクションではないため、片方だけ成功しうる。batch/atomic APIは提供しない。
- 本ライブラリが今回提供するSQLite操作はINSERTのみ。直接読み取りはconsumer側で行う。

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
