# agent-skills-argument-extractor

A dual-use Agent Skill that extracts shell-style `--flag value` pairs from free-form prompts, validates them against a registered Pydantic schema, and emits a deterministic JSON payload. Runs as a standalone CLI for humans / CI **and** is loaded on-demand by AI agents (Claude Code, Cursor, etc.) that need to convert a free-form user request into typed parameters before invoking a downstream tool.

- **What it does** — see [`SKILL.md`](.agents/skills/argument-extractor/SKILL.md)
- **How to use it** — see [`USAGE.md`](.agents/skills/argument-extractor/USAGE.md)
- **How to add a new schema** — see [`references/schema-design.md`](.agents/skills/argument-extractor/references/schema-design.md)

## Installation

### Install everything

```sh
# project-scoped: drops skills under ./<agent>/skills/ for the agents detected in this repo
npx skills add carlosmarte/agent-skills-argument-extractor

# user-scoped: drops skills under ~/<agent>/skills/ (available across every project)
npx skills add carlosmarte/agent-skills-argument-extractor -g
```

### Preview before installing

```sh
npx skills add carlosmarte/agent-skills-argument-extractor --list
```

### Install one skill at a time

Each row shows the exact command to add just that skill globally to Claude Code. Drop the
`-g` for project scope, change `-a claude-code` for a different agent, add `-y` for CI.

| Skill | Install command |
| ----- | --------------- |
| [`argument-extractor`](.agents/skills/argument-extractor/SKILL.md) | `npx skills add carlosmarte/agent-skills-argument-extractor --skill argument-extractor -g -a claude-code` |

> **Runtime dep:** `argument-extractor` requires `pydantic>=2.0` in the Python environment that
> runs `scripts/extract.py`. Install it with `pip install 'pydantic>=2.0'` or `uv add pydantic`.
> No other runtime dependencies; the extractor itself has no LLM SDK imports.

### Combining skills, agents, and scope

```sh
# install globally to Claude Code (non-interactive — good for CI bootstrap)
npx skills add carlosmarte/agent-skills-argument-extractor \
  --skill argument-extractor \
  -g -a claude-code -y

# install into Cursor (project scope)
npx skills add carlosmarte/agent-skills-argument-extractor --skill '*' -a cursor

# install across all detected agents in the current repo
npx skills add carlosmarte/agent-skills-argument-extractor --all
```

### Manage installed skills

```sh
npx skills list                              # show what's installed
npx skills update argument-extractor         # pull latest version of one skill
npx skills update -g                         # update all global skills
npx skills remove argument-extractor         # uninstall
```

Full CLI reference: [vercel-labs/skills](https://github.com/vercel-labs/skills).

## Alternative: one-shot install via curl

If you'd rather clone the whole repo once and symlink every skill into `~/.claude/skills/`
(no per-skill picking, no Node required on the install path), use the bundled installer:

```sh
curl -fsSL https://raw.githubusercontent.com/carlosmarte/agent-skills-argument-extractor/main/install.sh | bash
```

```sh
wget -qO- https://raw.githubusercontent.com/carlosmarte/agent-skills-argument-extractor/main/install.sh | bash
```

The installer clones the repo into `~/.agent-skills-argument-extractor` and creates one symlink per skill in
`~/.claude/skills/<name>`. Re-running fast-forwards the checkout and refreshes the symlinks —
it is fully idempotent.

Pass flags after `-s --` to customize:

```sh
# install + run the extractor's golden-file smoke test over the linked skill immediately
curl -fsSL https://raw.githubusercontent.com/carlosmarte/agent-skills-argument-extractor/main/install.sh | bash -s -- --run

# install to a different checkout location
curl -fsSL https://raw.githubusercontent.com/carlosmarte/agent-skills-argument-extractor/main/install.sh | bash -s -- --prefix="$HOME/code/agent-skills-argument-extractor"

# pin to a specific tag / branch / commit
curl -fsSL https://raw.githubusercontent.com/carlosmarte/agent-skills-argument-extractor/main/install.sh | bash -s -- --ref=v0.1.0

# point the symlinks at a non-default loader directory
curl -fsSL https://raw.githubusercontent.com/carlosmarte/agent-skills-argument-extractor/main/install.sh | bash -s -- --link-dir="$HOME/.config/agents/skills"
```

## Skills

| Skill | Purpose |
| ----- | ------- |
| [`argument-extractor`](.agents/skills/argument-extractor/SKILL.md) | Tokenize a free-form prompt (shlex), pair `--flag value` arguments, validate against a registered Pydantic schema, and emit deterministic JSON. Self-correcting: validation failures exit non-zero with a machine-readable error report designed to be re-fed into an LLM re-ask loop. Ships with a `vulnrem-run` reference schema (HTTPS URL, git ref-name, repo-relative path validators). |

## Quick example

```sh
python3 .claude/skills/argument-extractor/scripts/extract.py \
  --schema vulnrem-run \
  --prompt '--clone-url https://github.com/myorg/myrepo --branch main --setup-script scripts/setup.sh --test-script scripts/smoke.sh --vulns ./scans/vulns.jsonl'
```

```json
{
  "branch": "main",
  "clone_url": "https://github.com/myorg/myrepo",
  "setup_script": "scripts/setup.sh",
  "test_script": "scripts/smoke.sh",
  "vulns": "./scans/vulns.jsonl"
}
```

Bad input → exit 2 + a structured error report on stderr (one entry per failing field, with `field`, `reason`, `type`, `input`). See [`USAGE.md`](.agents/skills/argument-extractor/USAGE.md) for the full exit-code table and the re-ask loop.
