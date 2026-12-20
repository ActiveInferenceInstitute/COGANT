from pathlib import Path
from typing import Any

def inspect_run(
    path: Path | str,
    *,
    against: Path | str | None = ...,
    export_root: Path | str | None = ...,
    baseline_root: Path | str | None = ...,
) -> dict[str, Any]: ...
