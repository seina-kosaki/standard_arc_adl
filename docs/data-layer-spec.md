# 非同期データレイヤー仕様

## 目的

チーム配布可能なPythonモジュールとして、データ型ごとの保存処理をモジュール内のStrategyへ分離し、
呼び出し側がデータ形式ごとの保存処理を記述せずに済むようにする。

保存処理はバックグラウンドワーカーへオフロードし、実機制御や画像処理の処理遅延を低減する。

## 対象範囲

- Pythonパッケージ
- バックエンド/HTTP API: No。提供するAPIはPythonライブラリAPIのみ。
- フロントエンド: No。
- AI開発: いいえ。学習、推論、モデル評価、実行ログ、グラフは対象外。AI推論結果も単なる保存データとして扱う。
- 対象モジュール: `DataLayer`、`AsyncSaveQueue`、`PathResolver`、`SaveStrategy`、
  `StrategyDispatcher`、動的モデル、YAML設定。
- SQLite保存はINSERTのみ。CSVスキーマからのSQL変換ではなく、独立した`sqlite_schemas`を使用する。
  検索・更新・削除はCSV側のニーズも含めて将来検討とし、今回の対象外。
- SQLiteはPython標準の`sqlite3`を使い、依存を追加しない。

公開APIと外部読み取り契約は[公開API契約](contracts/data-layer-api.md)、
固定スキーマを持たないことと利用側定義の扱いは[データ辞書](database/data-dictionary.md)を参照する。

## 入出力

### 入力

- `DataManagerConfig`またはYAMLファイルのパス。
- 保存対象データ。
- 保存先を決める情報。
  - autoレイヤーでは `task`、`name_base`、`ext`
  - customレイヤーでは `layer_name`、`dir_name`、`name_base`、`ext`
  - CSVでは `schema_key`、行データ、保存先、ファイル名のいずれか
  - SQLiteでは `schema_key`と辞書、またはSQLite動的モデル、および保存先
- 独自保存形式を追加する場合は `predicate`と`SaveStrategy`。

### 出力

- YAML階層に従ったディレクトリとファイル。
- 保存要求ごとの完了結果。
- 保存失敗の情報。
- IDE補完用スタブ。指定時のみ生成する任意機能。
- SQLite設定に従ったDBファイルとテーブル、およびINSERTした行。

## 用語

- `DataLayer`: 保存APIのファサード。
- `SaveStrategy`: データ型または保存形式ごとの保存処理。
- `StrategyDispatcher`: データに対応するStrategyを選択する。
- `SaveHandle`: 保存要求1件を表し、`wait(timeout=None) -> SaveResult`で結果を取得する。
- `SaveResult`: 保存結果。保存先パス、成功可否、例外を保持する。
- `SaveFailure`: 保存に失敗した`SaveResult`。

## 保存契約

### 非同期保存

データを保存要求としてキューへ登録し、呼び出しスレッドをブロックしない。

保存メソッド名は`save_async`で始め、保存先・データ形式を表す語を続ける。
すべての保存メソッドは、要求の登録後に同じ型の`SaveHandle`を返す。

```python
handle = dl.save_async("pick", image, ".jpg", "strawberry")
result = handle.wait(timeout=1.0)
```

`wait()`は処理完了まで待つか、タイムアウト時にタイムアウトを示す。

公開する保存メソッドは以下の6つとする。

- `save_async(task, data, ext, name_base)`: autoレイヤーのtask先へ保存する。
- `save_async_named(layer_name, dir_name, data, ext, name_base)`: customレイヤーの名前付きディレクトリへ保存する。
- `save_async_csv(schema_key, row, base_path=None, layer_name=None, file_name=None)`: スキーマ付きCSVへ追記する。
- `save_async_model(model, base_path=None, layer_name=None, file_name=None)`: 動的モデルを対応するCSVへ保存する。
- `save_async_sqlite(schema_key, row, base_path=None, layer_name=None)`: 辞書をSQLiteへ1行追加する。
- `save_async_sqlite_model(model, base_path=None, layer_name=None)`: SQLite動的モデルを対応するテーブルへ1行追加する。

正常な保存要求の登録は`SaveHandle`を返す。入力検証やパス解決など、キュー登録前に判明する不正は
同期的に例外を発生させる。ワーカーで発生する保存失敗は`SaveHandle`の結果へ記録する。

旧名`save_to_named_dir`、`save_csv_with_schema`、`save_async_schema_log`は互換エイリアスとして残し、
新しい名前への移行を促す非推奨APIとする。エイリアスも同じ`SaveHandle`を返す。

### 保存完了の通知

`SaveResult`は最低限次の項目を持つ。

| 項目 | 型 | 説明 |
| --- | --- | --- |
| `path` | `pathlib.Path` | 保存先のフルパス |
| `succeeded` | `bool` | 保存が完了したか |
| `error` | `Exception \| None` | 保存失敗時の例外 |

成功時は保存先ファイルがディスク上で利用可能な状態になった時点を完了とする。

失敗時は`error`へ具体的な例外を保持し、秘密値やファイル本体は含めない。

### 終了時の一括完了

個別結果を確認する場合は各`SaveHandle.wait()`を使う。通常の終了処理では、別途完了待ち関数を呼ばず、
最後に`shutdown()`を1回呼べばよい。

`shutdown(timeout=None) -> list[SaveResult]`

- 新しい保存要求の登録を禁止する。
- キューに登録済みの要求をすべて完了させる。
- ワーカーを停止する。
- 登録済み要求すべての結果を返す。失敗をログだけで捨てない。
- `timeout`は秒数。省略時は全要求の完了まで待つ。
- 指定時間を超えた場合は`TimeoutError`を発生させる。オブジェクトは終了処理中となり、新規要求を拒否する。
- タイムアウト後に再度`shutdown()`を呼ぶと、残りを待機して全結果を返す。
- 終了後の再呼び出しは副作用なく、保存結果全件を返す。
- 終了後の保存API呼び出しは`RuntimeError`とする。

## Strategy拡張契約

`SaveStrategy`は次のインターフェイスを実装する。

```python
class SaveStrategy(ABC):
    def save(self, path: pathlib.Path, data: Any) -> None: ...
```

`StrategyDispatcher.resolve(data)`は、登録順に`predicate(data)`を評価し、
最初に一致したStrategyを選択する。

`register_strategy(predicate, strategy)`は、独自Strategyを先頭に登録する。
これによりチーム固有型や保存形式を標準ルールより優先できる。

標準Strategyは次の型を扱う。

| データ型 | 保存形式 |
| --- | --- |
| numpy.ndarray | `.tif`、`.tiff`、`.png`、`.jpg`、`.jpeg`、`.bmp`、`.webp` |
| PIL画像 | PILの保存形式 |
| pandas.DataFrame | CSV |
| Open3D PointCloud | `.ply` |
| スキーマ付き辞書 | CSVへの1行追記 |

任意のパッケージオプションについては、該当型の保存時だけ依存ライブラリを遅延importし、
未インストール時は日本語のインストール案内を例外へ含める。

HALCON対応は標準機能に含めない。HALCONを利用するチームまたはユーザーが独自の
`SaveStrategy`を実装し、`register_strategy()`で登録する。

## パス生成契約

### 自動レイヤー番号

`init_layer()`は既存ディレクトリを正規表現で厳密に判定し、
`{prefix}_{3桁以上の連番}`の最大値に1を加えて新規作成する。

候補ディレクトリは作成時に競合しないよう排他的に作成する。

連番は最小値ではなく最大値ベースとし、削除後の番号再利用をしない。

### ファイル番号

同一ディレクトリ・同一`name_base`・同一`ext`ごとに番号を予約する。

候補ファイルがすでに存在する場合は次の番号へ進める。

ファイル番号の予約は保存キューへの登録時に行い、同一プロセス内で直列化する。
連続する非同期呼び出しや同一プロセス内の複数`DataLayer`からの要求でも、
同じ出力先に同一番号を割り当てない。

各出力先を使用するプロセスは常に1つとする。複数プロセス間での番号重複防止は保証しない。
複数プロセスが同じ出力先へ書き込む運用は対象外とする。

### 名前の検証

`name_base`と`dir_name`はパス区切り文字を含む場合の安全性を検証する。
危険文字は`_`へ正規化するか、空になる場合は`ValueError`を返す。

`ext`は先頭が`.`であることを要求する。
空文字、ディレクトリを含む文字列、複数の拡張子区切りは不正とする。

パス解決の失敗は呼び出し側へ通知し、ログだけでスルーしない。

## ライフサイクル契約

`DataLayer`は保存ワーカーを1つ保持する。

利用側は最後に`shutdown()`を1回呼ぶ。これがキューの完了待ちとワーカー停止を兼ねる。

```python
dl = DataLayer("save_data.yaml")
dl.save_async("pick", image, ".jpg", "strawberry")
results = dl.shutdown()
failures = [result for result in results if not result.succeeded]
```

ライフサイクルを管理する公開関数は`shutdown()`に統一し、別の`wait_all_saved()`は設けない。

## YAML設定契約

既存のYAML構造を維持する。

```yaml
directories:
  base_dir: "./logs"
  hierarchy:
    - layer_name: "section"
      naming: "auto"
      tasks: ["pick", "inspect"]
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
```

既存設定名、`naming`、`parent`、`tasks`、`csv_schemas`の意味は変更しない。

YAML読み込み時に設定の型や必須項目が不正な場合は、
設定ファイル名またはキー名と不備内容を含む例外を返す。

秘密値は例外・ログ・出力へ含めない。

## SQLite保存契約

### YAML設定とモデル

`sqlite_schemas`はYAML最上位の独立した設定であり、`csv_schemas`とは変換・共用しない。
既存のCSV API、設定、挙動は変更しない。

以下は利用側の定義例であり、本パッケージに固定されたDB・テーブルではない。

```yaml
sqlite_schemas:
  inference_result:
    database: "vision.db"
    table: "推論結果"
    columns:
      id: {type: integer, nullable: false, primary_key: true, autoincrement: true}
      work_time: {type: text, nullable: false, auto_datetime: true}
      product_name: {type: text, nullable: false}
      count: {type: integer, nullable: false, default: 0}
      image_path: {type: text, nullable: true}
      inference: {type: json, nullable: true}
```

各`schema_key`に必須の`database`、`table`と、列を定義する`columns`を指定する。
`database`はファイル名のみとし、パスは許可しない。`table`は`schema_key`とは別の名前である。
`dl.sqlite_models.<schema_key>`からSQLite専用の動的モデルを参照でき、
モデル保存APIはモデルからスキーマを判定する。`stub_path`指定時にはSQLiteモデルのIDEスタブも生成する。
CSVモデルの`dl.models`は変更しない。
動的モデルの生成時は必須列の指定を要求する。自動採番、日時自動設定、既定値またはNULL可により
省略可能な列は指定を省略できる。

列型と保存形式は次のとおり。

| YAMLの型 | 受け付ける値 | SQLite型・保存形式 |
| --- | --- | --- |
| `integer` | 整数。`bool`は除外 | `INTEGER` |
| `real` | 整数または実数。`bool`は除外 | `REAL` |
| `text` | `str` | `TEXT` |
| `blob` | `bytes` | `BLOB` |
| `json` | JSON化可能な`dict`または`list` | `TEXT`にJSON文字列として格納 |

| 列設定 | 動作・制約 |
| --- | --- |
| `nullable` | 省略時`false`。明示的なnullは`true`の列だけ許可する |
| `default` | 任意。指定列型に合う値のみ。`blob`、`json`では指定不可 |
| `primary_key` | 任意のbool。テーブル内で主キーは1列まで |
| `autoincrement` | `integer`かつ主キーの列のみ指定可能 |
| `auto_datetime` | `text`のみ指定可能。`default`と併用不可 |

主キー列は`nullable: false`のみ許可し、`nullable: true`の指定は設定エラーとする。
列名は日本語、スペース、記号を含めてYAMLの列名どおりに扱う。
そのような列名は辞書のキー、またはモデル生成時の`model(**{"列 名": 値})`形式で指定できる。
Pythonの属性名として書けない列は、IDE補完用スタブの対象にしない。

列省略時は、自動採番、日時自動設定、`default`、`nullable`によるNULLの順に扱う。
どれにも該当しない列の省略はエラーとし、明示的なnullを省略と同一視しない。
辞書とモデルのどちらにも同じ保存時の規則を適用する。
日時自動設定は、保存要求受理時の実行環境ローカル時刻を
`YYMMDDhhmmss`の12桁数字（例: `261204100706`）で設定する。
列の明示値を優先し、明示値には12桁の数字文字列を要求する。
JSON非対応値はエラーとする。

表名・列名は日本語、スペース、記号、SQL予約語を許可するが、空文字とNULは拒否する。
SQL識別子は適切に引用し、`sqlite_`で始まるSQLite予約名やSQLite上で重複する名前はエラーとする。
YAML定義の不正はロード時にエラーとする。

画像パスは`text`、score・bbox・class probabilities等の構造化値は`json`で保存する。

### 保存先

保存先ディレクトリの選択はCSVと同じく、次の優先順位とする。

1. `base_path`
2. `layer_name`（既存のflat/customレイヤー）
3. 既定で最初のautoレイヤー

選択したディレクトリ内の`database`をDBファイルとする。
同じ保存先ディレクトリと`database`を共有する複数スキーマは、同じDBの別テーブルになる。
ファイル名が同じでも保存先ディレクトリが異なれば別DBとなる。
セッションごとの保存と共通の場所への保存は、既存レイヤーまたは`base_path`で指定する。

### 処理の流れと完了・失敗

1. `DataLayer`の保存APIで入力検証と保存先解決を行い、要求を登録する。
   schema不在、列不足、余分な列、型不正、JSON不正等は登録時に即時例外とする。
2. 保存ワーカーは要求順に順次処理し、ライブラリがSQLを生成する。利用者にSQL記述を要求しない。
3. DBまたはテーブルが未作成なら作成する。既存テーブルは下記の一致判定を行う。
4. INSERTを実行し、SQLiteのcommit後に成功とする。この時点で別接続・外部プロジェクトから読み取れる。

非同期のDB保存失敗は各要求の`SaveResult.error`で通知する。
`SaveResult.path`はDBファイルのパスであり、結果・ハンドルと終了処理は共通の保存契約に従う。
`shutdown()`で登録済みの全保存の完了を待つ。

複数テーブルへの書き込みは別々の`save_async_sqlite`要求として登録する。
各`SaveHandle`と結果は独立しており、一括トランザクションではない。片方だけ成功しうる。
複数テーブルを一体として保存するbatch/atomic APIは対象外とする。

### 既存テーブルとの一致判定

比較対象は列名、型、NULL可否、default、primary key、autoincrementとする。
列順は無視し、余分な列・不足列はいずれも不一致とする。
同じ意味の型・default表記は正規化して比較する。
既存の文字列主キーは、`NOT NULL`が明示されている場合に限り一致とする。
`json`のSQLite型は`TEXT`なので、既存の`TEXT`とSQLiteスキーマ上では区別できない。

不一致の場合は自動変更せず保存失敗とし、既存テーブルと既存データを変更しない。

## モジュール配布契約

コア機能と標準Strategyは1つのPythonパッケージとして配布する。
OpenCV、PIL、pandas、Open3DなどPythonから利用する標準保存形式の連携実装は本パッケージに含める。
外部ライブラリは必要な保存形式を使う場合にだけ導入できるよう、オプション依存として扱う。

HALCON連携実装およびHALCON依存関係は本パッケージに含めない。
HALCON利用者が環境に合わせて別途実装・管理する。

コアAPIはチーム固有のアプリケーション定数や特定データ型へ依存しない。

チーム固有Strategyは利用側で実装し、公開された`register_strategy()`を使って登録する。

## ログ契約

- 通常ログはライブラリ名と保存先パスを簡潔に記録する。
- 保存対象の画像・表・ファイル本体や秘密値は記録しない。
- 保存失敗は例外を保持し、ログと呼び出し側へ通知する。
- 外部ライブラリの例外は英語原文をそのまま表示せず、日本語で内容と対処を通知する。

## テスト受け入れ条件

次のテストを実データや固定外部パスを使わず、テスト用一時ディレクトリで実施する。

1. 6つの保存メソッドが同じ`SaveHandle`型を返す。
2. Strategyが対応する型ごとに正しい保存処理へ分岐する。
3. 未登録型を保存すると、キュー内の例外ではなく結果または例外として通知される。
4. 保存処理が失敗した場合、`SaveResult.error`から失敗を確認できる。
5. 同じディレクトリへ連続保存しても、ファイル名が重複しない。
6. 削除済み番号を含む自動レイヤーでも、最大連番より大きい番号を使用する。
7. customレイヤーへ名前付きディレクトリを作成できる。
8. 不正な`name_base`または`ext`でパスが生成されない。
9. `shutdown()`が未完了要求を完了させ、全件の`SaveResult`を返してからワーカーを停止する。
10. `shutdown()`後の保存要求は拒否される。
11. `shutdown()`を二重に呼び出しても副作用が起こらず、結果全件を返す。
12. 指定タイムアウト時に`TimeoutError`を通知し、再度の`shutdown()`で終了できる。
13. YAMLから動的生成したモデルを対応するスキーマへ保存できる。
14. 独自Strategyを登録すると標準Strategyより優先される。

### SQLite追加分

以下を一時DBで検証する。既存の受け入れ条件も引き続き満たすこと。

1. 辞書とSQLite動的モデルの双方でINSERTでき、モデルからスキーマを判定できる。
   `stub_path`指定時にSQLiteモデルのIDEスタブも生成される。
2. 未作成DB・テーブルを作成でき、同じDBの別テーブルと異なるDBへ保存できる。
   同じファイル名でも保存先が異なれば別DBになる。
3. `base_path`、`layer_name`、既定のautoレイヤーの優先順位で保存される。
4. 各列型、制約、JSON、日時自動設定と明示値優先、default、nullable、autoincrementが
   定義どおりに動作する。表名・列名の引用と不正名の拒否も確認する。
   主キー列で`nullable: true`が拒否され、記号や空白を含む列名を辞書と
   `model(**{"列 名": 値})`の両方で指定できること、Python属性として書けない列が
   補完スタブに含まれないことも確認する。
5. 不正なYAML定義はロード時に失敗する。schema不在、列不足、余分な列、型不正、
   JSON不正等は要求登録時の即時例外になる。
6. 一致する既存テーブルに保存できる。列順の違い、同義の型・default表記、
   文字列主キーの明示的な`NOT NULL`、JSONとTEXTの扱いを含めて判定する。
   不一致では保存に失敗し、既存テーブルとデータが保持される。
7. 成功結果はcommit後に得られ、`SaveResult.path`のDBを別接続から読み取れる。
   非同期DB保存失敗は`SaveResult.error`で確認できる。
8. 各`SaveHandle`で結果を取得でき、`shutdown()`で全保存の完了と結果を確認できる。
9. 複数テーブルの要求を登録順に処理し、結果が独立する。一方が失敗しても他方が成功しうる。
10. SQLite設定・APIを追加しても、既存CSV API・設定・挙動が変わらない。
