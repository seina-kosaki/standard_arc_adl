"""型チェッカー / IDE補完専用の自動生成スタブ（DO NOT rely on at runtime）。

このファイルは実行時の挙動に一切使われない。DataLayer は常にYAMLから
動的にモデルを構築するため、これが古くなっても実行時エラーにはならず、
補完の精度が落ちるだけ。YAMLを変更したら以下のコマンドで再生成すること:

    python -m async_data_layer.stubgen save_data.yaml -o <このファイル>
"""
from __future__ import annotations

from async_data_layer import BaseLogModel

class PackingLogModel(BaseLogModel):
    """packing_log 用の補完専用スタブ（実体は動的生成dataclass）。"""
    packing_num: str
    berry_num: int
    pack_weight: float


class ContainerLogModel(BaseLogModel):
    """container_log 用の補完専用スタブ（実体は動的生成dataclass）。"""
    producer_name: str
    container_id: str
    init_count: int


class TestLogModel(BaseLogModel):
    """test_log 用の補完専用スタブ（実体は動的生成dataclass）。"""
    producer_name: str
    A: int
    B: int
    C: int
    D: int
    E: int


class Image8classModel(BaseLogModel):
    """image_8class 用の補完専用スタブ（実体は動的生成dataclass）。"""
    producer_name: str
    A: int
    B: int
    C: int
    D: int
    E: int


class Group8classModel(BaseLogModel):
    """group_8class 用の補完専用スタブ（実体は動的生成dataclass）。"""
    producer_name: str
    A: int
    B: int
    C: int
    D: int
    E: int


class Models:
    """dl.models を cast(Models, dl.models) して使うための補完専用スタブ。"""
    packing_log: type[PackingLogModel]
    container_log: type[ContainerLogModel]
    test_log: type[TestLogModel]
    image_8class: type[Image8classModel]
    group_8class: type[Group8classModel]
