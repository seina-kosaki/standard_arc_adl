# パッケージ化手順書

このリポジトリでは、`build_wheel.py` と `build_profiles.py` を使い、配布用の Python wheel を作成します。通常のリリースでは設定ファイルのバージョンと対象を確認してビルドし、ライブラリを追加する場合は配布プロファイルを登録します。

## 1. 現在のビルド構成

| ファイル | 役割 | 変更が必要な場面 |
| --- | --- | --- |
| [`build_profiles.py`](../build_profiles.py) | 配布名、バージョン、ソース、含めるモジュール、依存関係など、各ライブラリの設定 | バージョン更新、新しいライブラリの追加、配布内容・依存関係の変更 |
| [`build_wheel.py`](../build_wheel.py) | pure / binary wheel の生成、成果物の配置、ビルドオプションの処理 | 共通のビルド動作や CLI オプションを変更するときだけ |
| [`venv/build_env/pyproject.toml`](../venv/build_env/pyproject.toml) | ビルド用環境の依存関係（setuptools、wheel、Cython） | ビルドツールの依存関係を変更するとき |
| `venv/build_env/.venv/` | 上記設定から作成するビルド用仮想環境 | `pyproject.toml` の変更後に `uv sync` で同期 |
| [`src/async_data_layer/`](../src/async_data_layer) | `async-data-layer` の実装と型スタブ | 配布する実装・公開API・型情報を変更するとき |
| [`README.md`](../README.md) | `async-data-layer` の説明。プロファイルの `readme_path` から wheel の説明文にも使用 | 利用方法やパッケージ説明を変更するとき |
| [`azure-pipelines.yaml`](../azure-pipelines.yaml) | Windows / Linux、Python バージョンごとのビルドと成果物の公開 | CI 対象の追加・変更、成果物名や公開処理の変更 |
| `.gitignore` | `dist/`、`build/` などの生成物を除外 | 通常は変更不要 |

`build_wheel.py` は `uv run --no-project` で動作します。したがって、この wheel 生成手順ではルートの `pyproject.toml` を参照しません。配布時のメタデータは `build_profiles.py` の `BuildProfile` が管理します。

## 2. 既存パッケージをビルドする

### 前提

- リポジトリのルートでコマンドを実行する。
- `uv` がインストール済みである。
- ビルド用環境は [`venv/build_env/pyproject.toml`](../venv/build_env/pyproject.toml) で管理し、作成先は `venv/build_env/.venv/` とする。
- `venv/build_env/.venv/` が未作成の場合、または同環境の依存定義を変更した場合は、`uv sync` で同期する。
- binary wheel を作る Python バージョンが利用可能である。未導入のバージョンは `uv` が取得します。

### Windows / PowerShell

ビルド用環境を作成または更新する場合は、その `pyproject.toml` があるディレクトリで同期します。

```powershell
Set-Location C:\work\data_manager\venv\build_env
uv sync
```

各ビルド時は仮想環境を有効化してからリポジトリのルートへ移動し、`python` でビルドスクリプトを実行します。

```powershell
Set-Location C:\work\data_manager\venv\build_env
.\.venv\Scripts\Activate.ps1
Set-Location C:\work\data_manager
python .\build_wheel.py --target async-data-layer --mode both --python-versions 3.10 --clean-dist-before
```

上記は `async-data-layer` の pure wheel と、Python 3.10 の binary wheel を作る例です。Python 3.11 と 3.12 の binary wheel も必要な場合:

```powershell
python .\build_wheel.py --target async-data-layer --mode binary --python-versions 3.10 3.11 3.12 --clean-dist-before
```

`--mode` を `pure` または `binary` にすると片方だけを作成できます。`build_wheel.py` は内部で `uv run --no-project` を呼び出します。pure wheel は有効化した環境を使い、binary wheel は `--python-versions` で指定した Python を使います（有効化した環境と異なるバージョンは `uv` が別途選択します）。

PowerShell の実行ポリシーで `Activate.ps1` が拒否される場合は、組織のポリシーに従ってください。許可されている場合は、現在の PowerShell プロセスだけ実行ポリシーを一時変更してから有効化できます。

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

binary wheel はビルドした OS と Python ABI に対応します。Windows 用 wheel は Windows で、Linux 用 wheel は Linux でビルドしてください。異なる OS の wheel をひとつの環境から生成する設定ではありません。

### オプション

| オプション | 動作 |
| --- | --- |
| `--target async-data-layer` | ビルド対象を指定する。省略時または `all` では全プロファイルが対象 |
| `--mode pure` | Python ソースを収録する pure wheel を作成 |
| `--mode binary` | Cython 拡張を含む binary wheel を作成 |
| `--mode both` | pure と binary の両方を作成 |
| `--python-versions 3.10 3.11` | binary wheel を作る Python バージョンを指定。pure wheel には適用されない |
| `--clean-dist-before` | ビルド開始前に対象の wheel 出力先を削除する。古い成果物との混同を避ける場合に指定 |
| `--no-clean-build-after` | ビルド後に一時 `build/` ディレクトリを残す。調査目的以外では通常不要 |

### 成果物

`async-data-layer` の wheel は次の場所に出力されます。

- pure: `dist/async-data-layer/pure/`
- binary: `dist/async-data-layer/binary/`

通常、pure wheel のファイル名は `py3-none-any`、binary wheel は Python / ABI / OS を示すタグを含みます。生成された wheel のタグが、配布先の Python バージョンと OS に合うことを確認してください。

## 3. wheel の内容を変更する

### 実装モジュールを追加・削除する

1. 実装ファイルを `src/async_data_layer/` に追加または変更する。
2. [`build_profiles.py`](../build_profiles.py) の `BUILD_PROFILES["async-data-layer"].module_specs` を更新する。
   - `module_name`: パッケージ内のモジュール名。拡張子 `.py` は付けない。
   - `source_file`: `src/async_data_layer/` からの相対パス。
   - `compile_to_extension`: binary wheel で Cython 拡張にするなら既定値 `True`。拡張化せず Python のまま配布するモジュールは `False`。
3. pure / binary の両方をビルドし、wheel に必要なモジュールが入っていることを確認する。

`.py` の配布対象は `module_specs` に列挙したものです。`*.pyi` は `src/async_data_layer/` 以下からビルド時にコピーされます。新しいサブパッケージを追加する場合は `package_dirs` にもそのディレクトリを登録してください。

### 公開API・型情報を変更する

- 実装と公開シンボル: `src/async_data_layer/` の該当する `.py` と `__init__.py`
- 静的型情報: 対応する `.pyi`。`package_data` は `*.pyi` と `py.typed` を wheel に含める設定
- API の利用説明: `README.md`
- 変更の回帰確認: 既存テストに該当ケースがあれば実行し、必要なテストを追加する

実装だけを変更して `.pyi` を更新しないと、wheel に入る型情報と実際の API が食い違うことがあります。

### 依存関係・コマンドを変更する

[`build_profiles.py`](../build_profiles.py) の対象 `BuildProfile` を変更します。

- `install_requires`: 常に必要な依存関係
- `extras_require`: `pip install async-data-layer[extra名]` で任意に追加する依存関係
- `entry_points["console_scripts"]`: インストール後に使う CLI コマンド

追加した依存関係や CLI を `README.md` のインストール方法・利用例にも反映してください。

### バージョンを更新する

リリース時は次の両方を同じバージョンにそろえます。

1. [`build_profiles.py`](../build_profiles.py) の `BUILD_PROFILES["async-data-layer"].version` — wheel の配布バージョン
2. [`src/async_data_layer/__init__.py`](../src/async_data_layer/__init__.py) の `__version__` — 実行時に参照するバージョン

Azure Pipelines の API reference 公開処理は wheel ファイル名からバージョンを読み取るため、wheel のバージョンも更新してから実行してください。

## 4. 新しいライブラリをパッケージに追加する

1. ソースを `src/<python_package_name>/` に配置し、配布する実装ファイルと型スタブを用意する。
2. [`build_profiles.py`](../build_profiles.py) の先頭付近にソース / 配布先のパス定数を追加する。
3. 同ファイルの `BUILD_PROFILES` に、新しい `BuildProfile` を追加する。
   - 辞書キーと `lib_name`: ビルド時に使う配布名（`--target` の値）。
   - `package_name`: Python の import 名。
   - `version`, `source_root`, `dist_root`: バージョンとコピー元・一時配布先。
   - `module_specs`, `package_dirs`: 配布するモジュールとパッケージディレクトリ。
   - `install_requires`, `extras_require`, `entry_points`: wheel の依存関係と CLI（必要な場合）。
   - `wheel_dist_dir`: 成果物の出力先。ライブラリごとに別の場所を指定する。
   - `package_data`, `copy_data_files`, `make_py_typed`: 型スタブ・追加ファイルを含める場合に設定する。
   - `description`, `readme_path`, `python_requires`: パッケージ説明に必要な情報を設定する。
4. 新しい対象名でビルドする。たとえば辞書キーを `my-library` にした場合:

   ```powershell
   python .\build_wheel.py --target my-library --mode both --python-versions 3.10 --clean-dist-before
   ```

5. [`azure-pipelines.yaml`](../azure-pipelines.yaml) に自動ビルドを追加する場合、Windows / Linux の各 job で `--target`、成果物の publish パス、artifact 名を新しい対象に合わせる。Python バージョンを追加する場合は `variables.pythonVersions` および各 job の matrix も更新する。
6. API reference も自動公開する場合は、同 YAML の `GenerateApiReference` と `PublishApiReference` にある `async-data-layer` 固有の wheel 検索、パッケージ名、artifact 名、公開先を新しいライブラリに合わせる。wheel の CI ビルドだけなら、この API reference 段階は変更不要。

`build_wheel.py` は `BUILD_PROFILES` から対象を選び、同じ処理でビルドするため、プロファイル追加だけなら通常変更不要です。新しいビルド方式や共通 CLI 動作が必要な場合に限り、同ファイルの `parse_args`、子ビルドコマンド生成、およびビルド処理を変更します。

## 5. CI と配布について

[`azure-pipelines.yaml`](../azure-pipelines.yaml) は現在、Windows / Linux の Python 3.10 / 3.11 / 3.12 で binary wheel をビルドし、Azure Pipelines artifact として公開します。wheel を PyPI 等へアップロードする処理とは別です。

API reference の段階では `async-data-layer` の wheel から `.pyi` を取り出し、`async-data-layer-api-reference` として Azure Artifacts に公開します。ライブラリや公開先を追加する場合は、該当する artifact 名・feed 設定も確認してください。

## 6. ビルド後の確認

1. 指定した pure / binary wheel がそれぞれの出力先にあることを確認する。
2. wheel のファイル名のバージョン、Python / ABI / OS タグが想定どおりであることを確認する。
3. 対応環境のクリーンな仮想環境に wheel をインストールし、公開 API の import と代表的な処理を確認する。
4. 既存テストを実行する。

binary wheel はビルドした Python / OS に合わせて確認します。pure wheel も、配布対象とする最小 Python バージョンを含めて確認してください。

SQLiteの配布確認には、インストール済みwheelを読み込んで辞書・動的モデルの保存とDB読取りを確認する
[`test/test_packaged_sqlite.py`](../test/test_packaged_sqlite.py)を使用できます。
