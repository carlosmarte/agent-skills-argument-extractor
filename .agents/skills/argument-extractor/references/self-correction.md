# Self-correction — the re-ask loop in detail

The extractor exits with code `2` and a structured error report on stderr whenever validation fails. The loop that turns that error back into a corrected payload runs *outside* the CLI — the CLI stays deterministic and offline. This doc describes the loop.

## The contract

On exit 2, stderr contains a single JSON object:

```json
{
  "schema": "<name>",
  "errors": [
    { "field": "<dotted.path>", "reason": "<one-sentence>", "type": "<pydantic-code>", "input": <the bad value> },
    ...
  ],
  "hint": "Re-prompt the source (user or LLM) with the failing fields above; do NOT invoke downstream tools."
}
```

The shape is intentionally flat and self-describing so it can be pasted verbatim into a re-ask prompt — no transformation step, no string-templating glue.

## The loop

```
┌──────────────────────────────────────────────────────────┐
│  1. user_prompt  ──►  extract.py --schema X --prompt "…" │
│                                                          │
│  2. exit 0?  ─ yes ─►  hand JSON to downstream tool      │
│                                                          │
│      exit 2?  ─ yes ─►  read error report from stderr    │
│                                                          │
│  3. build a re-ask prompt:                               │
│        original_prompt                                   │
│        + "\nThe extractor rejected the previous          │
│           attempt. Fix these fields and re-emit          │
│           the full command with all --flags:"            │
│        + json.dumps(error_report)                        │
│                                                          │
│  4. send re-ask prompt to your LLM                       │
│                                                          │
│  5. take the model's reply, feed it back into            │
│     extract.py at step 1                                 │
│                                                          │
│  6. cap retries at N (default 2). After N, surface       │
│     the final error report to the human operator.        │
└──────────────────────────────────────────────────────────┘
```

The blueprint calls this "Program-driven Self-Correction" — the reasoning loop happens inside the model's active context, not in an external system, because the model can see exactly which field failed and why. That makes the correction much cheaper than a generic "try again" prompt.

## Retry budget

Two retries is the sane default:

- **Attempt 0** — first parse.
- **Attempt 1** — re-ask with the full error report.
- **Attempt 2** — re-ask with the error report *plus* the JSON Schema (`extract.py --describe <name>`) inlined. By this point the model has both the diagnosis and the contract; if it still fails, the problem is the prompt, not the model.

After attempt 2, stop. Hand the error report to the human operator. A model that can't satisfy the schema after seeing it is going to burn tokens forever, not converge.

## Anti-patterns

- **Truncating the error report.** If there are five errors, send all five. The model fixes them in one pass; truncating forces serial round-trips that compound mistakes.
- **Re-asking without naming the schema.** "Please try again" is a worse prompt than "the `vulnrem-run` schema rejected your output with these errors: …". The schema name is grounding context — give it back to the model.
- **Looping without an upper bound.** Always cap retries. A budgetless loop is how a $0.02 extraction turns into a $40 incident.
- **Mutating the original prompt between attempts.** Append the error report; don't rewrite the user's wording. You want the model to correct *its own* output, not re-interpret a prompt you've editorialized.

## When *not* to invoke the loop

If exit code is `3` (unknown schema) or `64` (bad CLI usage), the LLM cannot help — these are operator errors. Surface them directly.

If exit code is `2` but every error has `type == "missing"` and zero fields were extracted, that usually means the user's prompt was conversational and did not actually contain `--flag` pairs. Asking the model to "fix" a non-existent payload will hallucinate one. Instead, ask the human operator for the flags.
