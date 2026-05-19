---
name: argument-extractor
description: Extract structured CLI-style arguments (`--flag value` pairs) from unstructured natural-language prompts, validate them against a registered Pydantic/JSON Schema, and emit a deterministic JSON payload. Dual-use — runs as a standalone CLI for humans / CI pipelines AND is loaded on demand by AI agents that need to convert a free-form user request into typed parameters before invoking a downstream tool. Use when a prompt contains shell-style flags such as `--clone-url https://… --branch main --setup-script scripts/setup.sh --test-script scripts/smoke.sh --vulns ./scans/vulns.jsonl` and a downstream tool needs them as a validated object, or when you need to add a new schema for a different argument set.
metadata:
  tier: project
---

# argument-extractor — Self-Correcting CLI Argument Extractor

## Purpose

Convert unstructured natural-language prompts that contain shell-style `--flag value` pairs into a validated, typed JSON object that a downstream tool can consume directly. The extractor follows the **dual-use** paradigm: the core logic is a standalone Python CLI, and this `SKILL.md` describes how an AI agent should discover, invoke, and recover from validation failures.

The pipeline is:

```
Unstructured prompt
  → tokenize (shlex)
  → flag/value pairing
  → schema validation (Pydantic)
  → ✓ structured JSON  (stdout, exit 0)
  → ✗ error report     (stderr, exit 2)  ── re-ask loop ──┐
                                                          │
  ←─────────────── re-prompt with error trace ────────────┘
```

## CLI surface

The script lives at `scripts/extract.py`. Invoke it directly with `python3` (or `uv run`):

```sh
python3 scripts/extract.py --schema <schema-name> --prompt "<free text>"
python3 scripts/extract.py --schema <schema-name> --stdin     # read prompt from stdin
python3 scripts/extract.py --list-schemas                     # show registered schemas
python3 scripts/extract.py --describe <schema-name>           # print the JSON Schema
```

Exit codes:

| Code | Meaning |
| ---- | ------- |
| `0`  | Extraction succeeded; JSON payload on stdout. |
| `2`  | Validation failed; structured error report on stderr. Re-ask the user or the LLM with the report inlined. |
| `3`  | Unknown schema name. |
| `64` | Bad CLI usage (missing required flag). |

## When the agent should invoke this skill

Trigger when the user's message contains **two or more** `--<flag> <value>` pairs that map to a known schema. Canonical example:

> "Please run vulnrem with `--clone-url https://github.com/myorg/myrepo --branch main --setup-script scripts/setup.sh --test-script scripts/smoke.sh --vulns ./scans/vulns.jsonl`"

Workflow:

1. **List schemas** — `python3 scripts/extract.py --list-schemas`. Pick the one whose required fields best match the flags in the prompt.
2. **Extract** — `python3 scripts/extract.py --schema vulnrem-run --prompt "<user message>"`.
3. **On exit 0** — pass the JSON payload to the downstream tool.
4. **On exit 2** — read the error report from stderr. The report names the field and the validation reason. Either:
   - Ask the user to supply / correct that flag, OR
   - If you have a generative model available, re-prompt it with the error trace appended (the "re-ask" loop from the blueprint) and re-run the extractor.
5. **Never** invoke downstream tools with unvalidated arguments. The exit code is the gate.

## Adding a new schema

Schemas are plain Python files under `scripts/schemas/`. Each file declares one Pydantic `BaseModel` subclass and registers it with `@register("<schema-name>")`.

Minimal template (also stored at `references/schema-template.py`):

```python
from pydantic import BaseModel, Field, HttpUrl
from .registry import register

@register("my-tool")
class MyToolArgs(BaseModel):
    """One-line description shown by --list-schemas."""
    clone_url: HttpUrl = Field(..., description="Git HTTPS URL to clone.")
    branch: str = Field("main", description="Branch to check out.")
```

Field names use snake_case in Python; the extractor accepts both `--clone-url` and `--clone_url` from the prompt and normalizes to the snake_case key.

## Layout

| Path | Purpose |
| ---- | ------- |
| `SKILL.md` | This file — discovery + agent instructions. |
| `scripts/extract.py` | CLI entry point. Tokenize → pair → validate → emit JSON. |
| `scripts/schemas/registry.py` | `@register` decorator and lookup table. |
| `scripts/schemas/vulnrem.py` | Reference schema for the canonical example. |
| `scripts/schemas/__init__.py` | Auto-imports every sibling module so registrations fire. |
| `references/schema-design.md` | How to design good schemas (constraints, descriptions, Union types). |
| `references/self-correction.md` | The re-ask loop in detail — how to feed validation errors back to an LLM. |
| `references/integration-frameworks.md` | Wiring the extractor into LangChain, Semantic Kernel, AutoGen. |
| `assets/schemas/vulnrem-run.json` | The JSON Schema export of the reference Pydantic model (for non-Python callers). |
| `assets/fixtures/` | Example prompts + expected JSON outputs used as golden files. |

## Design invariants

1. **Deterministic first.** Tokenization uses `shlex.split` — no LLM is required for the canonical `--flag value` case. The LLM only enters the loop when validation fails and the prompt was free-form enough that the deterministic pairing missed a field.
2. **Schema is the contract.** Validation rejects unknown fields, missing required fields, and type mismatches. The downstream tool never sees an un-validated object.
3. **Errors are machine-readable.** Failures emit a JSON object `{"errors": [{"field": "...", "reason": "...", "input": "..."}], "schema": "..."}` on stderr — designed to be pasted back into a re-ask prompt.
4. **No vendor lock-in.** The extractor depends only on `pydantic` (stdlib otherwise). No model SDK is imported.
