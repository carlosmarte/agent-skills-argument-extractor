"""Auto-import every schema module so @register decorators fire."""

from __future__ import annotations

import importlib
import pkgutil
from pathlib import Path

from . import registry  # re-export

__all__ = ["registry"]

_pkg_dir = Path(__file__).parent
for _mod in pkgutil.iter_modules([str(_pkg_dir)]):
    if _mod.name in {"registry", "__init__"}:
        continue
    importlib.import_module(f"{__name__}.{_mod.name}")
