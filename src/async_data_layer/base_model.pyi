from dataclasses import dataclass
from typing import Any


@dataclass
class BaseLogModel:
    day: str = ...
    log_name: str = ""

    def to_dict(self) -> dict[str, Any]: ...
