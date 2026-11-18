"""async_data_layer: YAMLを設定するだけで、階層ディレクトリ管理・非同期保存・
スキーマ由来のデータモデルまで一括して提供するフレームワーク。

コード生成ステップ（旧 generate_models.py）は存在しない。
`DataLayer(yaml_path)` を作った瞬間に、csv_schemas から dataclass が動的に構築され、
`dl.models.<schema_key>` で参照できる。
"""

from .base_model import BaseLogModel
from .async_queue import SaveHandle, SaveResult
from .config import DataManagerConfig, DirectoryConfig, ModelNamespace, SchemaConfig
from .data_manager import DataLayer
from .log_context import LogBuilder, LogContext
from .path_resolver import sanitize_file_name
from .stubgen import generate_stub, generate_stub_from_schemas
from .strategies import SaveStrategy, StrategyDispatcher

__all__ = [
    "DataLayer",
    "SaveHandle",
    "SaveResult",
    "DataManagerConfig",
    "DirectoryConfig",
    "SchemaConfig",
    "ModelNamespace",
    "BaseLogModel",
    "LogContext",
    "LogBuilder",
    "SaveStrategy",
    "StrategyDispatcher",
    "sanitize_file_name",
    "generate_stub",
    "generate_stub_from_schemas",
]

__version__ = "0.1.0"
