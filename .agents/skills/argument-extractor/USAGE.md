# USAGE — using the `argument-extractor` skill

This document is for **users** of the skill (humans typing prompts into Claude Code, or running the script directly from a terminal). For implementation detail see `SKILL.md`; for adding a new schema see `references/schema-design.md`.

---

## 1. The 30-second version

You have a prompt with shell-style flags:

```
--clone-url https://github.com/myorg/myrepo --branch main --setup-script scripts/setup.sh --test-script scripts/smoke.sh --vulns ./scans/vulns.jsonl
```

You want those flags turned into a validated JSON object before some downstream tool consumes them. Two ways to drive it:

| You want… | Do this |
| --- | --- |
| To validate from the shell, in a script, or in CI. | Run the CLI: `python3 scripts/extract.py --schema vulnrem-run --prompt "…"` |
| To let Claude Code (or any agent) do it as part of a conversation. | Just type the prompt — the agent loads this skill on-demand when it sees `--flag` pairs that match a registered schema. |

Both paths run the exact same Python code. There is no second implementation to keep in sync.

---

## 2. Driving the CLI directly (humans + scripts + CI)

### List what schemas are registered

```sh
python3 scripts/extract.py --list-schemas
# vulnrem-run    Inputs for a vulnrem agent run: clone a repo, set it up, smoke-test it, scan vulns.
```

### Extract from an inline prompt

```sh
python3 scripts/extract.py \
  --schema vulnrem-run \
  --prompt '--clone-url https://github.com/myorg/myrepo --branch main --setup-script scripts/setup.sh --test-script scripts/smoke.sh --vulns ./scans/vulns.jsonl'
```

You get JSON on stdout, exit 0:

```json
{
  "branch": "main",
  "clone_url": "https://github.com/myorg/myrepo",
  "setup_script": "scripts/setup.sh",
  "test_script": "scripts/smoke.sh",
  "vulns": "./scans/vulns.jsonl"
}
```

### Extract from stdin (good for piping)

```sh
cat my-prompt.txt | python3 scripts/extract.py --schema vulnrem-run --stdin
```

### Inspect a schema before using it

```sh
python3 scripts/extract.py --describe vulnrem-run
# prints the full JSON Schema — required fields, descriptions, type constraints
```

### Exit codes (use them as the gate in CI)

| Code | What happened | What to do |
| --- | --- | --- |
| `0` | Validation passed, JSON is on stdout. | Pipe it to the next step. |
| `2` | Validation failed, error report on stderr. | Read the JSON error report; fix the prompt; retry. |
| `3` | You named a schema that doesn't exist. | `--list-schemas` to see what's registered. |
| `64` | Missing `--schema` / `--prompt` / `--stdin`. | Look at the usage hint and add the missing flag. |

Bash gate example:

```sh
if json=$(python3 scripts/extract.py --schema vulnrem-run --stdin < prompt.txt); then
    ./run-vulnrem "$json"
else
    echo "extraction failed (exit $?), refusing to run downstream tool" >&2
    exit 1
fi
```

---

## 3. Driving it through Claude Code (or any agent)

You don't invoke the skill explicitly. The agent discovers it via the YAML frontmatter in `SKILL.md` at session start and loads the full instructions only when your message looks like a match.

### What "looks like a match" means

The agent activates the skill when your message contains **two or more `--flag value` pairs** and they map to a known schema. Examples that will trigger it:

> "Run vulnrem with `--clone-url https://github.com/x/y --branch main --setup-script scripts/setup.sh --test-script scripts/smoke.sh --vulns ./scans/vulns.jsonl`"

> "Please extract args from `--clone-url=… --branch=feature/x …` and validate"

Examples that will **not** trigger it (and shouldn't):

> "What does the vulnrem skill do?" — just a question, no flags.

> "Clone myorg/myrepo and run setup" — natural-language intent, no `--flag` syntax. The agent will ask you for the explicit flags or supply them itself.

### What happens after activation

1. The agent calls `extract.py --schema <name> --prompt "<your message>"` as a subprocess.
2. **Exit 0** → it passes the validated JSON to the downstream tool you asked for (e.g. it actually runs vulnrem).
3. **Exit 2** → it reads the error report, tells you which fields failed and why, and either asks you to correct them or attempts a single self-correction round (see `references/self-correction.md`). It will **not** silently fix and proceed.
4. The agent will tell you what schema it picked and what payload it extracted, so you can verify before any side-effecting tool runs.

### When to override the agent

You can always force the deterministic path by running the CLI yourself and pasting the JSON into the conversation:

```sh
python3 scripts/extract.py --schema vulnrem-run --prompt '…' | pbcopy
```

…then in chat: "use this payload exactly: { … }". This is the right move when:

- The prompt is ambiguous and you don't want the model guessing.
- You want a recorded artifact (e.g. for audit logs) of the exact extraction.
- You're scripting CI and the agent isn't in the loop at all.

---

## 4. Installing the skill in another project

The skill is self-contained — copy the directory and re-mirror the symlink:

```sh
# 1. copy the skill into the new repo
cp -R /path/to/this/.agents/skills/argument-extractor \
      ./.agents/skills/argument-extractor

# 2. mirror it into .claude/skills so Claude Code discovers it
mkdir -p .claude/skills
ln -s ../../.agents/skills/argument-extractor .claude/skills/argument-extractor

# 3. install the one runtime dep
pip install 'pydantic>=2.0'
# (or: uv add pydantic)
```

That's it. No build step, no registration file to edit. Adding the symlink is what makes it visible to the harness; the `agentskills-detect-orphaned` and `agentskills-mirror-to-claude` skills automate this if you forget.

---

## 5. Adding a new schema (one-page version)

You want a new schema called `pr-comment-post` with flags `--repo`, `--pr`, `--body`:

1. Create `scripts/schemas/pr_comment.py`:

   ```python
   from pydantic import BaseModel, Field
   from .registry import register

   @register("pr-comment-post")
   class PRCommentArgs(BaseModel):
       """Post a comment on a GitHub PR."""
       repo: str = Field(..., description="owner/repo, e.g. myorg/myrepo.")
       pr:   int = Field(..., ge=1, description="PR number (positive integer).")
       body: str = Field(..., min_length=1, description="Comment body.")
   ```

2. Regenerate the JSON Schema asset (the only "build" step):

   ```sh
   python3 scripts/extract.py --describe pr-comment-post > assets/schemas/pr-comment-post.json
   ```

3. You're done. `--list-schemas` now shows it; the next agent session picks it up automatically.

For constraint patterns (URLs, regex, paths, custom validators), see `references/schema-design.md`.

For copy-paste boilerplate, see `references/schema-template.py`.

---

## 6. Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| `argument-extractor requires pydantic>=2.0` on first run | Pydantic not installed in the active Python. | `pip install 'pydantic>=2.0'` or `uv add pydantic`. |
| Exit 2 with `"errors": [{ "type": "missing", ... }]` for every field | Your prompt didn't actually contain `--flag` pairs (the tokenizer saw zero flags). | Re-state the prompt with explicit `--flag value` syntax. |
| Exit 2 only on one field with a `url_parsing` or `value_error` reason | The flag is present but its value violates a validator (bad URL, absolute path, etc.). | Read the `reason` string in the error report — it's written as instructions, not a stack trace. |
| Agent doesn't activate the skill even though my prompt has flags | The schema name didn't match. | Run `--list-schemas` to see what's registered; if your flags don't match any schema, add one (§5). |
| `exit=3 unknown_schema` | You typed a schema name that isn't registered. | `--list-schemas` and pick a real one. |
| Symlink in `.claude/skills/` resolves to nothing | Relative target broken by a directory move. | `ln -sf ../../.agents/skills/argument-extractor .claude/skills/argument-extractor`. |

---

## 7. What this skill is NOT

- **Not an intent classifier.** It does not guess what tool to run; you (or your agent) pick the schema name. It only validates the args.
- **Not an LLM caller.** No model SDK is imported. The optional re-ask loop runs in the *calling* agent, not inside the CLI (see `references/self-correction.md`).
- **Not a safety sandbox.** It validates *shape* and *content rules* (e.g. "no absolute paths"). It does not execute the resulting payload or sandbox the downstream tool — that's the next layer's job.
