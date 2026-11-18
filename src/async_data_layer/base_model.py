"""すべての動的生成モデルの共通基底クラス。"""

from __future__ import annotations

import datetime
from dataclasses import asdict, dataclass, field


@dataclass
class BaseLogModel:
    """すべてのログモデルで共通する基本項目。

    SchemaConfig が動的に構築するモデルは、すべてこのクラスを継承する。
    "day" / "log_name" カラムは YAML 側の csv_schemas に書かれていても、
    ここで共通定義されるためモデル生成時にはスキップされる。
    """

    day: str = field(default_factory=lambda: datetime.date.today().strftime("%Y-%m-%d"))
    log_name: str = ""

    def to_dict(self) -> dict:
        return asdict(self)
