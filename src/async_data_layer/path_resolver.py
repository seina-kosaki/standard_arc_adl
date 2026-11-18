"""タスクキー／グループ／カスタムディレクトリから保存先パスを解決する。"""

from __future__ import annotations

import pathlib
import re
import threading

from .config import DirectoryConfig

_INVALID_NAME_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
_RESERVATION_LOCK = threading.Lock()
_NEXT_FILE_NUMBERS: dict[tuple[pathlib.Path, str, str], int] = {}


def sanitize_file_name(name: str) -> str:
    """ファイル名/ディレクトリ名として安全な文字列に正規化する。

    custom レイヤーのサブディレクトリ名・CSVファイル名はユーザーが自由に指定できるため、
    パス区切り文字等の危険な文字を安全な文字へ正規化する。
    """
    if not isinstance(name, str):
        raise TypeError("ファイル名/ディレクトリ名は文字列で指定してください。")
    cleaned = _INVALID_NAME_CHARS.sub("_", name.strip())
    if not cleaned:
        raise ValueError("ファイル名/ディレクトリ名を空にすることはできません。")
    if cleaned in {".", ".."}:
        raise ValueError("'.' または '..' はファイル名/ディレクトリ名に指定できません。")
    return cleaned


def _validate_extension(ext: str) -> str:
    if not isinstance(ext, str) or not re.fullmatch(r"\.[A-Za-z0-9]+", ext):
        raise ValueError("ext は'.jpg'のように、先頭のドットと英数字だけで指定してください。")
    return ext


class PathResolver:
    """YAML定義のレイヤー順に従い、タスク／グループ配下の保存先パスを解決する。"""

    def __init__(self, config: DirectoryConfig) -> None:
        self._cfg = config
        self._task_to_layer: dict[str, str] = {}
        for layer in config.hierarchy:
            for task in layer.get("tasks", []):
                self._task_to_layer[task] = layer["layer_name"]

    def resolve(
        self,
        task: str,
        name_base: str,
        ext: str,
        layer_paths: dict[str, pathlib.Path],
        reserve: bool = True,
    ) -> pathlib.Path:
        """連番付きのファイルパスを返す（auto レイヤーの task サブディレクトリ向け）。"""
        layer_name = self._task_to_layer.get(task)
        if layer_name is None:
            raise KeyError(f"Task '{task}' is not defined in YAML hierarchy")

        parent = layer_paths.get(layer_name)
        if parent is None:
            raise RuntimeError(f"Layer '{layer_name}' path is not initialized. Call the corresponding init method first.")

        task_dir = parent / task
        return self.resolve_in_dir(task_dir, name_base, ext, reserve=reserve)

    def resolve_in_dir(
        self, directory: pathlib.Path, name_base: str, ext: str, reserve: bool = True
    ) -> pathlib.Path:
        """指定ディレクトリ内で連番付きファイル名を解決する（汎用）。"""
        name_base = sanitize_file_name(name_base)
        ext = _validate_extension(ext)
        directory.mkdir(parents=True, exist_ok=True)
        pattern = re.compile(rf"^{re.escape(name_base)}_(\d+){re.escape(ext)}$")
        with _RESERVATION_LOCK:
            resolved_directory = directory.resolve()
            reservation_key = (resolved_directory, name_base, ext)
            existing_numbers = []
            for candidate in directory.iterdir():
                match = pattern.match(candidate.name)
                if match:
                    existing_numbers.append(int(match.group(1)))
            idx = max(max(existing_numbers, default=0) + 1, _NEXT_FILE_NUMBERS.get(reservation_key, 1))
            while True:
                path = directory / f"{name_base}_{idx:03}{ext}"
                if not path.exists():
                    if reserve:
                        _NEXT_FILE_NUMBERS[reservation_key] = idx + 1
                    return path
                idx += 1

    def resolve_schema_csv(
        self,
        schema_key: str,
        base_path: pathlib.Path,
        file_name: str | None = None,
    ) -> pathlib.Path:
        """スキーマキーに対応する CSV パスを返す。

        file_name が指定されていればそれをファイル名として使用し（拡張子は自動補完）、
        未指定の場合は schema_key.csv を使用する。
        """
        stem = sanitize_file_name(file_name) if file_name else sanitize_file_name(schema_key)
        if not stem.endswith(".csv"):
            stem += ".csv"
        return base_path / stem
