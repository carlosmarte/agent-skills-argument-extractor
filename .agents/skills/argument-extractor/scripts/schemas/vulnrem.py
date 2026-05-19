"""Reference schema for the canonical example in SKILL.md:

    --clone-url https://github.com/myorg/myrepo
    --branch main
    --setup-script scripts/setup.sh
    --test-script  scripts/smoke.sh
    --vulns        ./scans/vulns.jsonl
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath

from pydantic import BaseModel, Field, HttpUrl, field_validator

from .registry import register

_BRANCH_RE = re.compile(r"^(?!/)(?!.*//)(?!.*\.\.)[A-Za-z0-9._/\-]+(?<!/)(?<!\.lock)$")


@register("vulnrem-run")
class VulnremRunArgs(BaseModel):
    """Inputs for a vulnrem agent run: clone a repo, set it up, smoke-test it, scan vulns."""

    clone_url: HttpUrl = Field(
        ...,
        description="HTTPS git URL of the target repository.",
    )
    branch: str = Field(
        "main",
        description="Branch to check out. Defaults to 'main'.",
    )
    setup_script: str = Field(
        ...,
        description="Repo-relative path to the setup script (e.g. scripts/setup.sh).",
    )
    test_script: str = Field(
        ...,
        description="Repo-relative path to the smoke-test script (e.g. scripts/smoke.sh).",
    )
    vulns: str = Field(
        ...,
        description="Path to a JSONL file of vulnerability findings.",
    )

    @field_validator("branch")
    @classmethod
    def _branch_shape(cls, v: str) -> str:
        if not _BRANCH_RE.match(v):
            raise ValueError(
                "branch must match git ref-name rules (no leading '/', no '..', "
                "no '//', no trailing '/' or '.lock')"
            )
        return v

    @field_validator("setup_script", "test_script")
    @classmethod
    def _script_path(cls, v: str) -> str:
        p = PurePosixPath(v)
        if p.is_absolute():
            raise ValueError("script path must be repo-relative, not absolute")
        if ".." in p.parts:
            raise ValueError("script path must not contain '..'")
        return str(p)

    @field_validator("vulns")
    @classmethod
    def _vulns_path(cls, v: str) -> str:
        if not v.endswith((".jsonl", ".json")):
            raise ValueError("vulns path must end in .jsonl or .json")
        return v
