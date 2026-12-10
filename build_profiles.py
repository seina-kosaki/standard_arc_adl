"""複数ライブラリのwheelビルド設定を管理する。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class BuildMode(str, Enum):
    """wheelのビルド方式を表す。

    Attributes:
        PURE (str): Pythonソースをそのまま収録する方式。
        BINARY (str): PythonソースをCythonで拡張モジュール化する方式。
    """

    PURE = "pure"
    BINARY = "binary"


@dataclass(frozen=True)
class ModuleSpec:
    """配布対象のPythonモジュールを定義する。

    Args:
        module_name (str): パッケージ配下のモジュール名。
        source_file (str): source_rootから見たPythonファイルパス。
        compile_to_extension (bool): binaryビルドで拡張モジュール化するか。
    """

    module_name: str
    source_file: str
    compile_to_extension: bool = True


@dataclass(frozen=True)
class BuildProfile:
    """wheelビルド対象の設定を保持する。

    Args:
        lib_name (str): wheelの配布名。
        version (str): wheelのバージョン。
        source_root (Path): 元コードのルートディレクトリ。
        dist_root (Path): 配布用コードのルートディレクトリ。
        package_name (str): 対象ライブラリのパッケージ名。
        module_specs (list[ModuleSpec]): 配布対象モジュール。
        package_dirs (list[Path]): __init__.pyを配置するディレクトリ。
        copy_data_files (list[str]): source_rootからコピーする追加ファイル。
        package_data (dict[str, list[str]]): setupへ渡すpackage_data。
        install_requires (list[str]): インストール時に必要な依存ライブラリ。
        wheel_dist_dir (Path): wheelの出力先ルートディレクトリ。
        make_py_typed (bool): py.typedを作成するか。
        default_build_mode (BuildMode): デフォルトのビルド方式。
        python_requires (str | None): 対応するPythonバージョン。
        platform_dependent (bool): pureモードでもOS依存wheelとして扱うか。
        pure_python_tag (str): pureモードのPythonタグ。
        pure_abi_tag (str): pureモードのABIタグ。
    """

    lib_name: str
    version: str
    source_root: Path
    dist_root: Path
    package_name: str
    module_specs: list[ModuleSpec]
    package_dirs: list[Path]
    copy_data_files: list[str] = field(default_factory=list)
    package_data: dict[str, list[str]] = field(default_factory=dict)
    install_requires: list[str] = field(default_factory=list)
    wheel_dist_dir: Path = Path("dist")
    make_py_typed: bool = False
    default_build_mode: BuildMode = BuildMode.BINARY
    python_requires: str | None = None
    platform_dependent: bool = False
    pure_python_tag: str = "py3"
    pure_abi_tag: str = "none"
    description: str = ""
    readme_path: Path | None = None
    extras_require: dict[str, list[str]] = field(default_factory=dict)
    entry_points: dict[str, list[str]] = field(default_factory=dict)

    def get_wheel_dist_dir(self, build_mode: BuildMode) -> Path:
        """ビルド方式ごとのwheel出力先を取得する。

        Args:
            build_mode (BuildMode): wheelのビルド方式。

        Returns:
            Path: wheelの出力先。
        """
        return self.wheel_dist_dir / build_mode.value


ASYNC_DATA_LAYER_PACKAGE = "async_data_layer"
ASYNC_DATA_LAYER_SOURCE_ROOT = Path("src/async_data_layer")
ASYNC_DATA_LAYER_DIST_ROOT = Path("async_data_layer")


BUILD_PROFILES: dict[str, BuildProfile] = {
    "async-data-layer": BuildProfile(
        lib_name="async-data-layer",
        version="0.2.0",
        source_root=ASYNC_DATA_LAYER_SOURCE_ROOT,
        dist_root=ASYNC_DATA_LAYER_DIST_ROOT,
        package_name=ASYNC_DATA_LAYER_PACKAGE,
        module_specs=[
            ModuleSpec(module_name="async_queue", source_file="async_queue.py"),
            ModuleSpec(module_name="base_model", source_file="base_model.py"),
            ModuleSpec(module_name="config", source_file="config.py"),
            ModuleSpec(module_name="data_manager", source_file="data_manager.py"),
            ModuleSpec(module_name="log_context", source_file="log_context.py"),
            ModuleSpec(module_name="path_resolver", source_file="path_resolver.py"),
            ModuleSpec(module_name="sqlite_storage", source_file="sqlite_storage.py"),
            ModuleSpec(
                module_name="strategies",
                source_file="strategies.py",
                compile_to_extension=False,
            ),
            ModuleSpec(module_name="stubgen", source_file="stubgen.py"),
        ],
        package_dirs=[ASYNC_DATA_LAYER_DIST_ROOT],
        package_data={
            ASYNC_DATA_LAYER_PACKAGE: ["*.pyi", "py.typed"],
        },
        install_requires=["PyYAML"],
        extras_require={
            "cv": ["opencv-python-headless"],
            "pillow": ["Pillow"],
            "pandas": ["pandas"],
            "open3d": ["open3d"],
        },
        entry_points={
            "console_scripts": [
                "async-data-layer-stubgen=async_data_layer.stubgen:main",
            ],
        },
        wheel_dist_dir=Path("dist/async-data-layer"),
        description="YAML設定による階層ディレクトリ管理と非同期データ保存ライブラリ",
        readme_path=Path("README.md"),
        make_py_typed=True,
        default_build_mode=BuildMode.BINARY,
        python_requires=">=3.10",
        platform_dependent=False,
        pure_python_tag="py3",
        pure_abi_tag="none",
    ),
}
