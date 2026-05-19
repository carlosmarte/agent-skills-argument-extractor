# Integration — wiring the extractor into LangChain, Semantic Kernel, AutoGen

The CLI is the contract. Every framework integration calls `python3 scripts/extract.py …` as a subprocess (or imports `scripts.extract.main`) and reads exit code + stdout/stderr. None of them require code changes to the extractor itself — that's the whole point of the dual-use design.

## LangChain / LangGraph

LangChain has first-class support for binding a Pydantic model as a tool. The cleanest path is to import the schema directly and let LangChain handle the tool-calling protocol:

```python
from langchain_core.tools import tool
from schemas.vulnrem import VulnremRunArgs

@tool("vulnrem_run", args_schema=VulnremRunArgs)
def vulnrem_run(**kwargs) -> str:
    """Run vulnrem against a target repository (validated by VulnremRunArgs)."""
    # kwargs are already validated — LangChain ran the schema for us.
    return subprocess.check_output(["./run-vulnrem.sh", *_flatten(kwargs)])
```

When the model output fails schema validation, LangChain's `ToolException` carries the same field/reason data the CLI surfaces — pipe it back into a `RunnableRetry` with a custom error handler. Two retries is the cap.

For agents that need a *list* of available schemas, use the CLI subprocess form and have LangChain parse `--list-schemas` output as a multi-tool registry. This is the right shape when the schema set grows beyond a half-dozen.

## Semantic Kernel

Semantic Kernel models tools as **plugins** with strongly-typed function signatures. The extractor maps cleanly onto a single plugin with one method per schema:

```python
from semantic_kernel.functions import kernel_function
from schemas.vulnrem import VulnremRunArgs

class ArgumentExtractorPlugin:
    @kernel_function(name="extract_vulnrem_run", description="Extract vulnrem-run args from a free-form prompt.")
    def extract_vulnrem_run(self, prompt: str) -> str:
        result = subprocess.run(
            ["python3", "scripts/extract.py", "--schema", "vulnrem-run", "--prompt", prompt],
            capture_output=True, text=True,
        )
        if result.returncode != 0:
            raise ValueError(result.stderr)  # SK surfaces this to the planner
        return result.stdout
```

The kernel's dependency-injection layer means the plugin can hold a database connection, an HTTP client, or any other service the validator needs — injected at plugin-instantiation time, not on every call.

## AutoGen

AutoGen splits *reasoning* (an `AssistantAgent`) from *execution* (a `UserProxyAgent`). The extractor lives on the execution side. The reasoning agent is told the schema via the standard tool-calling decorator; the proxy actually shells out:

```python
from autogen import AssistantAgent, UserProxyAgent, register_function
from schemas.vulnrem import VulnremRunArgs

def extract_vulnrem(prompt: str) -> dict:
    result = subprocess.run(
        ["python3", "scripts/extract.py", "--schema", "vulnrem-run", "--prompt", prompt],
        capture_output=True, text=True,
    )
    if result.returncode == 0:
        return json.loads(result.stdout)
    # Return the error report so the assistant can re-ask itself.
    raise ValueError(result.stderr)

assistant = AssistantAgent("planner", llm_config={...})
proxy     = UserProxyAgent("executor", human_input_mode="NEVER", code_execution_config={"use_docker": False})

register_function(
    extract_vulnrem,
    caller=assistant,                       # decorator #1: who decides to call
    executor=proxy,                         # decorator #2: who physically runs
    name="extract_vulnrem",
    description="Validate vulnrem args from prompt; raise on schema failure.",
)
```

The blueprint's "dual-decorator design pattern" maps exactly onto AutoGen's `caller=` / `executor=` split. The cognitive layer never executes code; the execution layer never decides what to call.

## Pure-subprocess fallback

If the host framework isn't on this list, every integration collapses to the same three-line shape:

```python
proc = subprocess.run(["python3", "scripts/extract.py", "--schema", NAME, "--prompt", PROMPT],
                     capture_output=True, text=True)
if proc.returncode == 0:
    payload = json.loads(proc.stdout)
else:
    raise SchemaError(proc.stderr)         # exit 2 → re-ask, exit 3/64 → operator error
```

That's the whole API. Anything more elaborate is the framework's wrapper — not the extractor's contract.
