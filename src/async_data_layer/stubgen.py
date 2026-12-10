"""IDE / 型チェッカー向けの補完用スタブを生成するツール。

重要な前提:
    生成されるファイルは補完・型チェックのためだけに使われる。
    DataLayer は実行時、常に YAML から動的にモデルを構築するため、
    このスタブが実際の YAML とズレていてもプログラムが壊れることはない
    （せいぜい dl.models.xxx の補完・型ヒントが不正確になるだけ）。
    つまり「手動同期を忘れると壊れる」という旧 generate_models.py の問題を
    再導入するものではない。

使い方:
    python -m async_data_layer.stubgen save_data.yaml -o models_stub.py

生成された models_stub.py 側の使い方:

    from typing import cast
    from async_data_layer import DataLayer
    from .models_stub import Models

    dl = DataLayer("save_data.yaml")
    models = cast(Models, dl.models)   # 以降 models.packing_log に補完が効く

    tracker = LogContext.get_model(models.packing_log)
"""

from __future__ import annotations

import argparse
import keyword
import pathlib

import yaml

_TYPE_NAMES = {"str": "str", "int": "int", "float": "float", "bool": "bool"}
_BASE_COLUMNS = {"day", "log_name"}


def _class_name_for(schema_name: str) -> str:
    return "".join(part.capitalize() for part in schema_name.split("_")) + "Model"


def generate_stub(yaml_path: str | pathlib.Path) -> str:
    """save_data.yaml から、補完専用スタブファイルの中身(文字列)を生成する。"""
    with open(yaml_path, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    schemas = raw.get("csv_schemas", {})
    return generate_stub_from_schemas(
        schemas, source_hint=pathlib.Path(yaml_path).name,
        sqlite_schemas=raw.get("sqlite_schemas", {}),
    )


def generate_stub_from_schemas(
    schemas: dict, source_hint: str = "save_data.yaml", sqlite_schemas: dict | None = None,
) -> str:
    """csv_schemas の生データ(dict)から、直接スタブ文字列を生成する。

    DataLayer が既に読み込み済みの SchemaConfig.raw_schemas() から、
    YAMLファイルを再度読み直すことなくスタブを生成する場合に使う
    （DataLayer(..., stub_path=...) の自動生成はこちらを使う）。
    """
    lines = [
        '"""型チェッカー / IDE補完専用の自動生成スタブ（DO NOT rely on at runtime）。',
        "",
        "このファイルは実行時の挙動に一切使われない。DataLayer は常にYAMLから",
        "動的にモデルを構築するため、これが古くなっても実行時エラーにはならず、",
        "補完の精度が落ちるだけ。YAMLを変更したら以下のコマンドで再生成すること:",
        "",
        f"    python -m async_data_layer.stubgen {source_hint} -o <このファイル>",
        '"""',
        "from __future__ import annotations",
        "",
        "from async_data_layer import BaseLogModel",
        "",
    ]

    class_names: dict[str, str] = {}
    for schema_name, schema_info in schemas.items():
        class_name = _class_name_for(schema_name)
        class_names[schema_name] = class_name
        columns = schema_info.get("columns", {})

        lines.append(f"class {class_name}(BaseLogModel):")
        lines.append(f'    """{schema_name} 用の補完専用スタブ（実体は動的生成dataclass）。"""')
        has_field = False
        for col_name, col_meta in columns.items():
            if col_name in _BASE_COLUMNS:
                continue
            py_type = _TYPE_NAMES.get(col_meta.get("type", "str"), "str")
            lines.append(f"    {col_name}: {py_type}")
            has_field = True
        if not has_field:
            lines.append("    pass")
        lines.append("")
        lines.append("")

    lines.append("class Models:")
    lines.append('    """dl.models を cast(Models, dl.models) して使うための補完専用スタブ。"""')
    for schema_name, class_name in class_names.items():
        lines.append(f"    {schema_name}: type[{class_name}]")
    if not class_names:
        lines.append("    pass")

    if sqlite_schemas:
        lines.extend(["", "", "from typing import Any", ""])
        sqlite_classes = {}
        type_names = {
            "integer": "int", "real": "float", "text": "str", "blob": "bytes", "json": "dict | list",
        }
        for index, (schema_name, schema_info) in enumerate(sqlite_schemas.items()):
            class_name = f"SQLiteModel{index}"
            sqlite_classes[schema_name] = class_name
            lines.append(f"class {class_name}:")
            fields = [
                (name, meta) for name, meta in schema_info["columns"].items()
                if name.isidentifier() and not keyword.iskeyword(name)
            ]
            for name, meta in fields:
                nullable = " | None" if meta.get("nullable", False) else ""
                lines.append(f"    {name}: {type_names[meta['type']]}{nullable}")
            lines.append("    def __init__(self, **values: Any) -> None: ...")
            lines.append("")
        lines.append("class SQLiteModels:")
        for schema_name, class_name in sqlite_classes.items():
            if schema_name.isidentifier() and not keyword.iskeyword(schema_name):
                lines.append(f"    {schema_name}: type[{class_name}]")
        if not any(name.isidentifier() and not keyword.iskeyword(name) for name in sqlite_classes):
            lines.append("    pass")

    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="save_data.yaml からIDE補完用のスタブを生成する")
    parser.add_argument("yaml_path", help="対象の save_data.yaml")
    parser.add_argument("-o", "--output", default="models_stub.py", help="出力先ファイル")
    args = parser.parse_args()

    content = generate_stub(args.yaml_path)
    out_path = pathlib.Path(args.output)
    out_path.write_text(content, encoding="utf-8")
    print(f"補完用スタブを生成しました: {out_path}")


if __name__ == "__main__":
    main()
