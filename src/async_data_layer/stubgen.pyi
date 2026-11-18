from __future__ import annotations

import pathlib
from typing import Any


def generate_stub(yaml_path: str | pathlib.Path) -> str: ...
def generate_stub_from_schemas(
    schemas: dict[str, Any], source_hint: str = "save_data.yaml"
) -> str: ...
def main() -> None: ...
