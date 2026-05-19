"""Schema registry — a name → Pydantic-model lookup table.

Schemas register themselves via `@register("<name>")` at import time.
`scripts/schemas/__init__.py` imports every sibling module so all
registrations fire before the CLI consults the registry.
"""

from __future__ import annotations

from typing import Dict, Type

from pydantic import BaseModel

_REGISTRY: Dict[str, Type[BaseModel]] = {}


def register(name: str):
    def _decorator(cls: Type[BaseModel]) -> Type[BaseModel]:
        if name in _REGISTRY:
            raise ValueError(f"schema {name!r} already registered by {_REGISTRY[name].__name__}")
        _REGISTRY[name] = cls
        return cls

    return _decorator


def get(name: str) -> Type[BaseModel]:
    if name not in _REGISTRY:
        raise KeyError(name)
    return _REGISTRY[name]


def names() -> list[str]:
    return sorted(_REGISTRY)


def describe(name: str) -> dict:
    cls = get(name)
    return cls.model_json_schema()
