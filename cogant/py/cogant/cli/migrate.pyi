from pathlib import Path
from typing import Any

CURRENT: str
MIGRATED: str
UNSUPPORTED: str
console: Any
migrate_app: Any

def migrate(path: Path = ..., dry_run: bool = ...) -> None: ...
def migrate_text(gnn_text: str) -> tuple[str, str]: ...
