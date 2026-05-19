#!/usr/bin/env python3
"""argument-extractor — CLI-first argument parser for free-form prompts.

Pipeline (matches the blueprint in SKILL.md):

    raw prompt
      → shlex tokenize
      → pair `--flag value` (also `--flag=value` and bare `--flag` booleans)
      → drop conversational prose around the flags
      → coerce keys snake_case
      → validate against a registered Pydantic model
      → emit JSON on stdout (exit 0) OR structured errors on stderr (exit 2)

Usage:
    python3 extract.py --schema vulnrem-run --prompt "...flags inline..."
    python3 extract.py --schema vulnrem-run --stdin
    python3 extract.py --list-schemas
    python3 extract.py --describe vulnrem-run

No LLM dependency. The optional re-ask loop (see references/self-correction.md)
runs *outside* this script: the agent reads the exit-2 error report from stderr,
re-prompts its own model, and re-invokes the CLI.
"""

from __future__ import annotations

import argparse
import json
import shlex
import sys
from typing import Any, Dict, List, Tuple

try:
    from pydantic import ValidationError
except ImportError:  # pragma: no cover
    sys.stderr.write(
        "argument-extractor requires pydantic>=2.0 — `pip install pydantic` or `uv add pydantic`\n"
    )
    sys.exit(127)

# Ensure schema modules register themselves before we consult the registry.
from schemas import registry  # noqa: E402  (import-after-try is intentional)


# ---------------------------------------------------------------------------
# Tokenization + flag pairing
# ---------------------------------------------------------------------------

def _tokenize(prompt: str) -> List[str]:
    """Split a free-form prompt into shell-style tokens.

    shlex.split with posix=True handles quoted values like
    `--message "hello world"` correctly. If the prompt is malformed
    (unbalanced quotes), fall back to a naive whitespace split rather
    than crashing — validation will catch any garbage downstream.
    """
    try:
        return shlex.split(prompt, posix=True)
    except ValueError:
        return prompt.split()


def _pair_flags(tokens: List[str]) -> Tuple[Dict[str, Any], List[str]]:
    """Walk tokens and pull out --flag value pairs.

    Returns (extracted, unmatched).
        extracted : dict of snake_case key → value (string or True for booleans)
        unmatched : tokens that weren't part of a flag pair (conversational prose)

    Supported forms:
        --foo bar         → {"foo": "bar"}
        --foo=bar         → {"foo": "bar"}
        --foo-bar baz     → {"foo_bar": "baz"}
        --flag            → {"flag": True}  (if the next token is another --flag or end)
    """
    extracted: Dict[str, Any] = {}
    unmatched: List[str] = []
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        if tok.startswith("--") and len(tok) > 2:
            body = tok[2:]
            if "=" in body:
                key, _, value = body.partition("=")
                extracted[_normalize_key(key)] = value
                i += 1
                continue
            key = _normalize_key(body)
            # Look ahead for a value.
            if i + 1 < n and not tokens[i + 1].startswith("--"):
                extracted[key] = tokens[i + 1]
                i += 2
            else:
                extracted[key] = True
                i += 1
        else:
            unmatched.append(tok)
            i += 1
    return extracted, unmatched


def _normalize_key(raw: str) -> str:
    return raw.replace("-", "_").strip().lower()


# ---------------------------------------------------------------------------
# Validation + error shaping
# ---------------------------------------------------------------------------

def _validate(schema_name: str, extracted: Dict[str, Any]) -> Tuple[int, Any]:
    """Run extracted dict through the named schema.

    Returns (exit_code, payload).
        exit_code 0  → payload is the validated model dump (dict).
        exit_code 2  → payload is the structured error report (dict).
        exit_code 3  → unknown schema; payload is an error string.
    """
    try:
        model_cls = registry.get(schema_name)
    except KeyError:
        return 3, {
            "error": "unknown_schema",
            "schema": schema_name,
            "available": registry.names(),
        }

    try:
        model = model_cls(**extracted)
    except ValidationError as exc:
        return 2, _shape_errors(schema_name, exc, extracted)
    return 0, model.model_dump(mode="json")


def _shape_errors(schema_name: str, exc: "ValidationError", extracted: Dict[str, Any]) -> Dict[str, Any]:
    """Turn a pydantic ValidationError into the machine-readable shape
    documented in SKILL.md design-invariant #3.

    The shape is intentionally flat and self-describing so that an agent
    can paste the report straight back into a re-ask prompt.
    """
    errors = []
    for err in exc.errors():
        loc = ".".join(str(p) for p in err.get("loc", []))
        errors.append({
            "field": loc,
            "reason": err.get("msg", "invalid"),
            "type": err.get("type", "value_error"),
            "input": extracted.get(loc, None),
        })
    return {
        "schema": schema_name,
        "errors": errors,
        "hint": "Re-prompt the source (user or LLM) with the failing fields above; do NOT invoke downstream tools.",
    }


# ---------------------------------------------------------------------------
# CLI plumbing
# ---------------------------------------------------------------------------

def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="argument-extractor",
        description="Extract --flag value pairs from a free-form prompt and validate against a registered schema.",
    )
    p.add_argument("--schema", help="Name of the registered schema to validate against.")
    src = p.add_mutually_exclusive_group()
    src.add_argument("--prompt", help="Inline prompt text. Mutually exclusive with --stdin.")
    src.add_argument("--stdin", action="store_true", help="Read the prompt from stdin.")
    p.add_argument("--list-schemas", action="store_true", help="List registered schemas and exit.")
    p.add_argument("--describe", metavar="SCHEMA", help="Print the JSON Schema for the named schema and exit.")
    p.add_argument(
        "--include-unmatched",
        action="store_true",
        help="Include the non-flag tokens (conversational prose) in the JSON output under _unmatched.",
    )
    return p


def main(argv: List[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    if args.list_schemas:
        for name in registry.names():
            cls = registry.get(name)
            doc = (cls.__doc__ or "").strip().splitlines()[0] if cls.__doc__ else ""
            print(f"{name}\t{doc}")
        return 0

    if args.describe:
        try:
            print(json.dumps(registry.describe(args.describe), indent=2, sort_keys=True))
            return 0
        except KeyError:
            print(json.dumps({"error": "unknown_schema", "schema": args.describe, "available": registry.names()}), file=sys.stderr)
            return 3

    if not args.schema:
        print("missing --schema (or use --list-schemas / --describe)", file=sys.stderr)
        return 64

    if args.stdin:
        prompt = sys.stdin.read()
    elif args.prompt is not None:
        prompt = args.prompt
    else:
        print("missing --prompt or --stdin", file=sys.stderr)
        return 64

    tokens = _tokenize(prompt)
    extracted, unmatched = _pair_flags(tokens)

    code, payload = _validate(args.schema, extracted)

    if code == 0:
        if args.include_unmatched:
            payload["_unmatched"] = unmatched
        json.dump(payload, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
        return 0

    json.dump(payload, sys.stderr, indent=2, sort_keys=True)
    sys.stderr.write("\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
