# Schema design — guidance for adding a new `--flag` set

Schemas live under `scripts/schemas/`. Each file declares **one** Pydantic `BaseModel` and registers it via `@register("<schema-name>")`. The CLI auto-imports every sibling module of `scripts/schemas/__init__.py`, so dropping a new file is enough — no manual wiring required.

## Three layers of correctness

| Layer | What it guarantees | Where it lives |
| --- | --- | --- |
| **Shape** | Required fields are present; types are correct. | `Field(...)` annotations on the model. |
| **Constraint** | Values fall inside a numeric range / regex / enum / length. | `Field(ge=…, le=…, pattern=…)` or `Annotated[..., Length(...)]`. |
| **Allowlist gate** | Content is *safe to execute* (e.g. a path doesn't escape the repo root, a URL points at an allowed host). | `@field_validator` methods — the place where domain-specific safety rules go. |

Shape + constraint together stop *malformed* input. The allowlist gate stops *malicious* or *destructive* input that happens to be well-formed. The blueprint explicitly calls out the difference: "schema validation guarantees the shape of the data is mathematically correct, whereas allowlist gating ensures the actual content of the parsed arguments is safe for execution." Do not collapse the two.

## Naming

- Schema name (the `@register` argument): kebab-case, suffixed with the action — e.g. `vulnrem-run`, `pr-comment-post`, `db-migrate-apply`. The name is what the agent picks via `--list-schemas`, so it must read like an intent.
- Field names: snake_case in the Python model. The extractor accepts both `--clone-url` and `--clone_url` from the prompt and normalizes to snake_case.

## Descriptions

Every `Field` should have a `description=` argument. The descriptions surface in `--describe <name>` and in the JSON Schema export under `assets/schemas/`. Agents reading those exports use the descriptions to decide whether a flag in the prompt maps to a given field — vague descriptions degrade the LLM's mapping quality the same way vague docstrings degrade autocomplete.

Bad:
```python
branch: str = Field("main", description="The branch.")
```

Good:
```python
branch: str = Field("main", description="Branch to check out. Must match git ref-name rules.")
```

## Union types — letting the model pick a sub-shape

When a single schema name covers multiple legitimate input shapes, expose them as a `Union[A, B]` rather than padding one model with optional fields. The blueprint notes: "providing multiple schema options using `Union` types allows the model to actively choose the most appropriate extraction schema based on the contextual nuances of the user's input." Example:

```python
from typing import Union

@register("notify")
class NotifyArgs(BaseModel):
    channel: Union[SlackChannel, EmailRecipient, PagerDutyService]
```

## Re-exporting the JSON Schema

After adding or modifying a schema, regenerate the asset so non-Python callers stay in sync:

```sh
python3 scripts/extract.py --describe <name> > assets/schemas/<name>.json
```

This is the only place where assets/ is updated. Treat it as a build artifact — never edit it by hand.

## Custom validators — checklist

When writing a `@field_validator`:

1. Reject early. The first invalid character is a fail; don't try to "clean up" the value.
2. Raise `ValueError` with a one-sentence reason. The text becomes the `reason` field in the error report and gets pasted into re-ask prompts — so write it as instructions, not as a stack trace ("must end in .jsonl or .json", not "regex mismatch on /\.jsonl$/").
3. Return the (possibly normalized) value. If you don't return, Pydantic uses `None`.

## What to refuse

- **Network reads inside validators.** Validators run synchronously on every extraction. Hitting the network to "verify the URL exists" turns a 10ms parse into a 2s round-trip and breaks offline use. If liveness matters, gate it in the downstream tool, not the validator.
- **Coercion that hides the user's mistake.** If the user wrote `--branch foo bar`, that's two tokens — fail with "branch must be a single token" rather than silently joining them. Coercion lies about the input shape.
