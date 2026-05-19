"""Copy-paste template for a new schema.

Place a copy at scripts/schemas/<your_name>.py, edit the class name +
register name + fields, and the CLI will pick it up automatically the
next time it runs (the schemas/__init__.py auto-imports siblings).
"""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

from .registry import register


@register("my-tool")
class MyToolArgs(BaseModel):
    """One-line description shown by `extract.py --list-schemas`."""

    # Required string field.
    target: str = Field(..., description="What to operate on.")

    # Optional with default + numeric constraint.
    retries: int = Field(3, ge=0, le=10, description="Retry budget.")

    # Boolean flag. The extractor sets this to True when --dry-run appears
    # bare (no following value).
    dry_run: bool = Field(False, description="Plan only; do not mutate state.")

    @field_validator("target")
    @classmethod
    def _target_shape(cls, v: str) -> str:
        if "/" in v:
            raise ValueError("target must not contain '/'")
        return v
