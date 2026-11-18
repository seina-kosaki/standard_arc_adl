"""指定したハードウェアライブラリをwheel化する。"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from Cython.Build import cythonize
from setuptools import Distribution, Extension, setup
from setuptools.command.bdist_wheel import bdist_wheel

from build_profiles import BUILD_PROFILES, BuildMode, BuildProfile


class BinaryDistribution(Distribution):
    """バイナリ拡張またはOS依存ファイルを含むdistributionとして扱わせる。"""

    @staticmethod
    def has_ext_modules() -> bool:
        """拡張モジュールを含むかを返す。

        Returns:
            bool: 環境依存wheelとして扱うためTrue。
        """
        return True


class BinaryDistributionWheel(bdist_wheel):
    """Cython拡張を含む環境依存wheelとして出力させる。"""

    def finalize_options(self) -> None:
        """wheelを非pure wheelとして設定する。"""
        super().finalize_options()
        self.root_is_pure = False


class PlatformPureDistributionWheel(bdist_wheel):
    """Python ABI非依存かつOS依存のwheelとして出力させる。"""

    python_tag = "py3"
    abi_tag = "none"

    def finalize_options(self) -> None:
        """wheelを非pure wheelとして設定する。"""
        super().finalize_options()
        self.root_is_pure = False

    def get_tag(self) -> tuple[str, str, str]:
        """wheelの互換性タグを取得する。

        Returns:
            tuple[str, str, str]: Pythonタグ、ABIタグ、platformタグ。
        """
        _, _, platform_tag = super().get_tag()

        return (
            self.python_tag,
            self.abi_tag,
            platform_tag,
        )


def parse_args() -> argparse.Namespace:
    """コマンドライン引数を解析する。

    Returns:
        argparse.Namespace: 解析済み引数。
    """
    parser = argparse.ArgumentParser(
        description="pure形式またはbinary形式のwheelを作成します。",
    )
    parser.add_argument(
        "--target",
        choices=[*sorted(BUILD_PROFILES), "all"],
        default="all",
        help="ビルド対象。省略時はall。",
    )
    parser.add_argument(
        "--mode",
        choices=[
            BuildMode.PURE.value,
            BuildMode.BINARY.value,
            "both",
        ],
        default="both",
        help="ビルド形式。pure、binary、bothのいずれか。",
    )
    parser.add_argument(
        "--python-versions",
        nargs="+",
        default=["3.10"],
        help="binary wheelを作成するPythonバージョン。",
    )
    parser.add_argument(
        "--child-build",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--clean-build-after",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="ビルド後にbuildディレクトリを削除する。",
    )
    parser.add_argument(
        "--clean-dist-before",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="親ビルド開始前にwheel出力先を削除する。",
    )
    return parser.parse_args()


def resolve_targets(target: str) -> list[str]:
    """ビルド対象を解決する。

    Args:
        target (str): コマンドラインで指定された対象。

    Returns:
        list[str]: 実際にビルドする対象一覧。
    """
    if target == "all":
        return sorted(BUILD_PROFILES)

    return [target]


def resolve_build_modes(mode: str) -> list[BuildMode]:
    """ビルド方式を解決する。

    Args:
        mode (str): コマンドラインで指定されたビルド方式。

    Returns:
        list[BuildMode]: 実際に使用するビルド方式一覧。
    """
    if mode == "both":
        return [
            BuildMode.PURE,
            BuildMode.BINARY,
        ]

    return [BuildMode(mode)]


def append_clean_option(
    command: list[str],
    *,
    clean_build_after: bool,
) -> None:
    """子ビルドコマンドへクリーンオプションを追加する。

    Args:
        command (list[str]): 子ビルドコマンド。
        clean_build_after (bool): ビルド後にbuildを削除するか。
    """
    if clean_build_after:
        command.append("--clean-build-after")
        return

    command.append("--no-clean-build-after")


def make_pure_child_command(
    *,
    target: str,
    clean_build_after: bool,
) -> list[str]:
    """pure wheel用の子ビルドコマンドを作成する。

    pureビルドでは特定のPythonバージョンを指定せず、
    現在のuv環境のPythonを使用する。

    Args:
        target (str): ビルド対象プロファイル名。
        clean_build_after (bool): ビルド後にbuildを削除するか。

    Returns:
        list[str]: subprocessへ渡すコマンド。
    """
    command = [
        "uv",
        "run",
        "--no-project",
        "--with",
        "setuptools>=70.1",
        "--with",
        "wheel",
        "--with",
        "Cython",
        "python",
        "build_wheel.py",
        "--target",
        target,
        "--mode",
        BuildMode.PURE.value,
        "--child-build",
    ]

    append_clean_option(
        command,
        clean_build_after=clean_build_after,
    )

    return command


def make_binary_child_command(
    *,
    python_version: str,
    target: str,
    clean_build_after: bool,
) -> list[str]:
    """binary wheel用の子ビルドコマンドを作成する。

    Args:
        python_version (str): ビルドに使用するPythonバージョン。
        target (str): ビルド対象プロファイル名。
        clean_build_after (bool): ビルド後にbuildを削除するか。

    Returns:
        list[str]: subprocessへ渡すコマンド。
    """
    command = [
        "uv",
        "run",
        "--no-project",
        "--python",
        python_version,
        "--with",
        "setuptools>=70.1",
        "--with",
        "wheel",
        "--with",
        "Cython",
        "python",
        "build_wheel.py",
        "--target",
        target,
        "--mode",
        BuildMode.BINARY.value,
        "--child-build",
    ]

    append_clean_option(
        command,
        clean_build_after=clean_build_after,
    )

    return command


def run_child_command(
    command: list[str],
    *,
    target: str,
    build_mode: BuildMode,
    python_version: str | None = None,
) -> None:
    """子ビルドコマンドを実行する。

    Args:
        command (list[str]): 実行するコマンド。
        target (str): ビルド対象プロファイル名。
        build_mode (BuildMode): ビルド方式。
        python_version (str | None): binaryビルドのPythonバージョン。

    Raises:
        subprocess.CalledProcessError: 子ビルドに失敗した場合。
    """
    version_text = python_version if python_version is not None else "current"

    print(
        f"[parent] build python={version_text}, target={target}, mode={build_mode.value}",
    )

    subprocess.run(command, check=True)


def run_pure_child_build(
    *,
    target: str,
    clean_build_after: bool,
) -> None:
    """pure wheelの子ビルドを実行する。

    Args:
        target (str): ビルド対象プロファイル名。
        clean_build_after (bool): ビルド後にbuildを削除するか。
    """
    command = make_pure_child_command(
        target=target,
        clean_build_after=clean_build_after,
    )

    run_child_command(
        command,
        target=target,
        build_mode=BuildMode.PURE,
    )


def run_binary_child_build(
    *,
    python_version: str,
    target: str,
    clean_build_after: bool,
) -> None:
    """binary wheelの子ビルドを実行する。

    Args:
        python_version (str): ビルドに使用するPythonバージョン。
        target (str): ビルド対象プロファイル名。
        clean_build_after (bool): ビルド後にbuildを削除するか。
    """
    command = make_binary_child_command(
        python_version=python_version,
        target=target,
        clean_build_after=clean_build_after,
    )

    run_child_command(
        command,
        target=target,
        build_mode=BuildMode.BINARY,
        python_version=python_version,
    )


def run_child_builds(args: argparse.Namespace) -> None:
    """指定された対象ごとに子ビルドを実行する。

    pure wheelはPythonバージョンを指定せず1回だけ作成する。
    binary wheelは指定されたすべてのPythonバージョンで作成する。

    Args:
        args (argparse.Namespace): コマンドライン引数。

    Raises:
        ValueError: binaryビルドでPythonバージョンが指定されていない場合。
    """
    targets = resolve_targets(args.target)
    build_modes = resolve_build_modes(args.mode)

    if BuildMode.BINARY in build_modes and not args.python_versions:
        msg = "binaryビルド用のPythonバージョンが指定されていません。"
        raise ValueError(msg)

    if args.clean_dist_before:
        for target in targets:
            clean_target_dist(BUILD_PROFILES[target])

    for target in targets:
        if BuildMode.PURE in build_modes:
            run_pure_child_build(
                target=target,
                clean_build_after=args.clean_build_after,
            )

        if BuildMode.BINARY in build_modes:
            for python_version in args.python_versions:
                run_binary_child_build(
                    python_version=python_version,
                    target=target,
                    clean_build_after=args.clean_build_after,
                )


def clean_target(profile: BuildProfile) -> None:
    """対象ライブラリの一時生成物を削除する。

    wheel出力先は削除しない。
    異なるPythonバージョンのwheelを同じ出力先へ蓄積できる。

    Args:
        profile (BuildProfile): ビルド対象の設定。
    """
    if profile.dist_root.exists():
        shutil.rmtree(profile.dist_root)

    clean_build_dir()

    for egg_info_dir in Path(".").glob("*.egg-info"):
        if egg_info_dir.is_dir():
            shutil.rmtree(egg_info_dir)


def clean_build_dir() -> None:
    """buildディレクトリを削除する。"""
    build_dir = Path("build")

    if build_dir.exists():
        shutil.rmtree(build_dir)


def clean_staging_package(profile: BuildProfile) -> None:
    """wheel作成用の一時パッケージディレクトリを削除する。

    プロジェクト直下に残った配布用パッケージが、
    インストール済みwheelを隠すことを防止する。

    Args:
        profile (BuildProfile): ビルド対象の設定。
    """
    if profile.dist_root.exists():
        shutil.rmtree(profile.dist_root)


def clean_target_dist(profile: BuildProfile) -> None:
    """対象ライブラリのwheel出力先を削除する。

    Args:
        profile (BuildProfile): ビルド対象の設定。
    """
    if profile.wheel_dist_dir.exists():
        shutil.rmtree(profile.wheel_dist_dir)


def find_source_init_file(
    profile: BuildProfile,
    package_dir: Path,
) -> Path | None:
    """配布先に対応する元コード側の__init__.pyを取得する。

    Args:
        profile (BuildProfile): ビルド対象の設定。
        package_dir (Path): 配布先パッケージディレクトリ。

    Returns:
        Path | None: 元コード側の__init__.py。
            存在しない場合はNone。
    """
    try:
        relative_dir = package_dir.relative_to(profile.dist_root)
    except ValueError:
        return None

    source_init = profile.source_root / relative_dir / "__init__.py"

    if source_init.exists():
        return source_init

    return None


def ensure_init_files(profile: BuildProfile) -> None:
    """配布用パッケージに__init__.pyを配置する。

    元コード側に対応する__init__.pyが存在する場合はコピーし、
    存在しない場合は空ファイルを作成する。

    Args:
        profile (BuildProfile): ビルド対象の設定。
    """
    for package_dir in profile.package_dirs:
        package_dir.mkdir(parents=True, exist_ok=True)

        destination_init = package_dir / "__init__.py"
        source_init = find_source_init_file(profile, package_dir)

        if source_init is not None:
            shutil.copy2(source_init, destination_init)
        elif not destination_init.exists():
            destination_init.write_text("", encoding="utf-8")


def copy_python_modules(
    profile: BuildProfile,
    *,
    only_uncompiled: bool = False,
) -> None:
    """Pythonモジュールを配布先へコピーする。

    Args:
        profile (BuildProfile): ビルド対象の設定。
        only_uncompiled (bool): binaryビルドで拡張化しないモジュールだけをコピーするか。

    Raises:
        FileNotFoundError: コピー元Pythonファイルが存在しない場合。
    """
    for module_spec in profile.module_specs:
        if only_uncompiled and module_spec.compile_to_extension:
            continue

        source_file = profile.source_root / module_spec.source_file
        destination_file = profile.dist_root / module_spec.source_file

        if not source_file.exists():
            msg = f"Pythonファイルが見つかりません。path={source_file}"
            raise FileNotFoundError(msg)

        destination_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_file, destination_file)


def copy_pyi_files(profile: BuildProfile) -> None:
    """型定義.pyiファイルを配布先へコピーする。

    Args:
        profile (BuildProfile): ビルド対象の設定。
    """
    for source_file in profile.source_root.rglob("*.pyi"):
        relative_path = source_file.relative_to(profile.source_root)
        destination_file = profile.dist_root / relative_path

        destination_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_file, destination_file)


def copy_data_files(profile: BuildProfile) -> None:
    """共有ライブラリや実行ファイルなどを配布先へコピーする。

    Args:
        profile (BuildProfile): ビルド対象の設定。

    Raises:
        FileNotFoundError: 追加ファイルが存在しない場合。
    """
    for relative_name in profile.copy_data_files:
        source_file = profile.source_root / relative_name
        destination_file = profile.dist_root / relative_name

        if not source_file.exists():
            msg = f"追加ファイルが見つかりません。path={source_file}"
            raise FileNotFoundError(msg)

        destination_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_file, destination_file)


def copy_py_typed(profile: BuildProfile) -> None:
    """PEP 561用のpy.typedを配布先に作成する。

    Args:
        profile (BuildProfile): ビルド対象の設定。
    """
    if not profile.make_py_typed:
        return

    source_file = profile.source_root / "py.typed"
    py_typed = profile.dist_root / "py.typed"
    py_typed.parent.mkdir(parents=True, exist_ok=True)
    if source_file.exists():
        shutil.copy2(source_file, py_typed)
    else:
        py_typed.write_text("", encoding="utf-8")


def make_extensions(profile: BuildProfile) -> list[Extension]:
    """Cython化対象のExtension一覧を作成する。

    Args:
        profile (BuildProfile): ビルド対象の設定。

    Returns:
        list[Extension]: Extensionのリスト。
    """
    return [
        Extension(
            name=f"{profile.package_name}.{module_spec.module_name}",
            sources=[
                str(profile.source_root / module_spec.source_file),
            ],
        )
        for module_spec in profile.module_specs
        if module_spec.compile_to_extension
    ]


def make_packages(profile: BuildProfile) -> list[str]:
    """setupに渡すpackage一覧を作成する。

    Args:
        profile (BuildProfile): ビルド対象の設定。

    Returns:
        list[str]: package名のリスト。
    """
    packages: list[str] = []

    for package_dir in profile.package_dirs:
        init_file = package_dir / "__init__.py"

        if not init_file.exists():
            continue

        packages.append(".".join(package_dir.parts))

    return packages


def prepare_profile(
    profile: BuildProfile,
    build_mode: BuildMode,
) -> None:
    """ビルド前に配布先のファイルを準備する。

    pureの場合はPythonファイルを配布先へコピーする。
    binaryの場合はPythonファイルをコピーせずCythonの入力元として使用する。
    追加ファイルはpureとbinaryの両方へコピーする。

    Args:
        profile (BuildProfile): ビルド対象の設定。
        build_mode (BuildMode): ビルド方式。
    """
    ensure_init_files(profile)

    if build_mode is BuildMode.PURE:
        copy_python_modules(profile)
    else:
        copy_python_modules(profile, only_uncompiled=True)

    copy_pyi_files(profile)
    copy_data_files(profile)
    copy_py_typed(profile)


def make_egg_base(
    profile: BuildProfile,
    build_mode: BuildMode,
) -> Path:
    """egg-infoの一時出力先を作成する。

    Args:
        profile (BuildProfile): ビルド対象の設定。
        build_mode (BuildMode): ビルド方式。

    Returns:
        Path: egg-infoの一時出力先。
    """
    normalized_name = profile.lib_name.replace("-", "_")
    egg_base = Path("build/egg-info") / build_mode.value / normalized_name
    egg_base.mkdir(parents=True, exist_ok=True)

    return egg_base


def set_setup_arguments(
    profile: BuildProfile,
    build_mode: BuildMode,
) -> Path:
    """setuptoolsへ渡すコマンドライン引数を設定する。

    Args:
        profile (BuildProfile): ビルド対象の設定。
        build_mode (BuildMode): ビルド方式。

    Returns:
        Path: wheelの出力先。
    """
    wheel_dist_dir = profile.get_wheel_dist_dir(build_mode)
    wheel_dist_dir.mkdir(parents=True, exist_ok=True)

    sys.argv = [
        sys.argv[0],
        "bdist_wheel",
        "--dist-dir",
        str(wheel_dist_dir),
    ]

    return wheel_dist_dir


def make_common_setup_kwargs(
    profile: BuildProfile,
    packages: list[str],
    egg_base: Path,
) -> dict[str, Any]:
    """setupに共通して渡す引数を作成する。

    Args:
        profile (BuildProfile): ビルド対象の設定。
        packages (list[str]): wheelへ含めるパッケージ一覧。
        egg_base (Path): egg-infoの一時出力先。

    Returns:
        dict[str, Any]: setupへ渡す共通引数。

    Raises:
        FileNotFoundError: READMEが指定されているが存在しない場合。
    """
    setup_kwargs: dict[str, Any] = {
        "name": profile.lib_name,
        "version": profile.version,
        "description": profile.description,
        "packages": packages,
        "package_data": profile.package_data,
        "install_requires": profile.install_requires,
        "extras_require": profile.extras_require,
        "entry_points": profile.entry_points,
        "include_package_data": False,
        "zip_safe": False,
        "options": {
            "egg_info": {
                "egg_base": str(egg_base),
            },
        },
    }

    if profile.python_requires is not None:
        setup_kwargs["python_requires"] = profile.python_requires

    if profile.readme_path is not None:
        if not profile.readme_path.exists():
            msg = f"READMEが見つかりません: {profile.readme_path}"
            raise FileNotFoundError(msg)

        setup_kwargs["long_description"] = profile.readme_path.read_text(
            encoding="utf-8",
        )
        setup_kwargs["long_description_content_type"] = "text/markdown"

    return setup_kwargs


def configure_platform_pure_tags(profile: BuildProfile) -> None:
    """OS依存pure wheelのPythonタグとABIタグを設定する。

    Args:
        profile (BuildProfile): ビルド対象の設定。
    """
    PlatformPureDistributionWheel.python_tag = profile.pure_python_tag
    PlatformPureDistributionWheel.abi_tag = profile.pure_abi_tag


def build_pure_profile(
    profile: BuildProfile,
    packages: list[str],
    egg_base: Path,
) -> None:
    """Pythonソース形式のwheelを作成する。

    platform_dependentがFalseの場合はpy3-none-any形式にする。
    platform_dependentがTrueの場合はpy3-none-platform形式にする。

    Args:
        profile (BuildProfile): ビルド対象の設定。
        packages (list[str]): wheelへ含めるパッケージ一覧。
        egg_base (Path): egg-infoの一時出力先。
    """
    setup_kwargs = make_common_setup_kwargs(
        profile=profile,
        packages=packages,
        egg_base=egg_base,
    )

    if not profile.platform_dependent:
        setup(**setup_kwargs)
        return

    configure_platform_pure_tags(profile)

    setup(
        **setup_kwargs,
        distclass=BinaryDistribution,
        cmdclass={
            "bdist_wheel": PlatformPureDistributionWheel,
        },
    )


def build_binary_profile(
    profile: BuildProfile,
    packages: list[str],
    egg_base: Path,
) -> None:
    """Cython形式のwheelを作成する。

    Windowsでは.pyd、Linuxでは.soを含むwheelを作成する。

    Args:
        profile (BuildProfile): ビルド対象の設定。
        packages (list[str]): wheelへ含めるパッケージ一覧。
        egg_base (Path): egg-infoの一時出力先。
    """
    extensions = make_extensions(profile)

    print(
        f"[build] extensions: {[extension.name for extension in extensions]}",
    )

    setup_kwargs = make_common_setup_kwargs(
        profile=profile,
        packages=packages,
        egg_base=egg_base,
    )

    setup(
        **setup_kwargs,
        ext_modules=cythonize(
            extensions,
            build_dir="build/cythonized",
            compiler_directives={
                "language_level": "3",
                "annotation_typing": False,
                "boundscheck": False,
                "wraparound": True,
            },
        ),
        distclass=BinaryDistribution,
        cmdclass={
            "bdist_wheel": BinaryDistributionWheel,
        },
    )


def build_profile(
    profile: BuildProfile,
    build_mode: BuildMode,
) -> None:
    """指定profileのwheelを作成する。

    Args:
        profile (BuildProfile): ビルド対象の設定。
        build_mode (BuildMode): ビルド方式。
    """
    print(f"[build] start: {profile.lib_name}")
    print(f"[build] mode: {build_mode.value}")
    print(f"[build] package: {profile.package_name}")
    print(f"[build] source_root: {profile.source_root}")
    print(f"[build] dist_root: {profile.dist_root}")

    prepare_profile(
        profile=profile,
        build_mode=build_mode,
    )

    packages = make_packages(profile)
    egg_base = make_egg_base(profile, build_mode)
    wheel_dist_dir = set_setup_arguments(profile, build_mode)

    print(f"[build] packages: {packages}")
    print(f"[build] wheel_dist_dir: {wheel_dist_dir}")

    if build_mode is BuildMode.PURE:
        build_pure_profile(
            profile=profile,
            packages=packages,
            egg_base=egg_base,
        )
    else:
        build_binary_profile(
            profile=profile,
            packages=packages,
            egg_base=egg_base,
        )

    print(
        f"[build] done: {profile.lib_name}, mode={build_mode.value}",
    )


def run_current_python_build(args: argparse.Namespace) -> None:
    """現在実行中のPythonでwheelを作成する。

    Args:
        args (argparse.Namespace): コマンドライン引数。

    Raises:
        ValueError: 子ビルドでallまたはbothが指定された場合。
    """
    if args.target == "all":
        msg = "child-buildでは--target allを使用できません。親モードで分割実行してください。"
        raise ValueError(msg)

    if args.mode == "both":
        msg = "child-buildでは--mode bothを使用できません。親モードで分割実行してください。"
        raise ValueError(msg)

    profile = BUILD_PROFILES[args.target]
    build_mode = BuildMode(args.mode)

    clean_target(profile)

    build_profile(
        profile=profile,
        build_mode=build_mode,
    )

    clean_staging_package(profile)

    if args.clean_build_after:
        clean_build_dir()


def main() -> None:
    """指定された対象をwheel化する。"""
    args = parse_args()

    if args.child_build:
        run_current_python_build(args)
        return

    run_child_builds(args)


if __name__ == "__main__":
    main()
