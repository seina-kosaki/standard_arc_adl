"""型チェッカー / IDE補完専用の自動生成スタブ（DO NOT rely on at runtime）。

このファイルは実行時の挙動に一切使われない。DataLayer は常にYAMLから
動的にモデルを構築するため、これが古くなっても実行時エラーにはならず、
補完の精度が落ちるだけ。YAMLを変更したら以下のコマンドで再生成すること:

    python -m async_data_layer.stubgen save_data.yaml -o <このファイル>
"""
from __future__ import annotations

from async_data_layer import BaseLogModel

class InspectionModel(BaseLogModel):
    """inspection 用の補完専用スタブ（実体は動的生成dataclass）。"""
    operator: str
    item_count: int
    weight: float


class Models:
    """dl.models を cast(Models, dl.models) して使うための補完専用スタブ。"""
    inspection: type[InspectionModel]
