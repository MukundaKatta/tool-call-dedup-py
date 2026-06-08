# tool-call-dedup-py

Session-scoped exact-duplicate detection for LLM tool calls. Prevents the same
tool + args combination from being executed twice within one session.

Agents frequently re-issue an identical tool call — the same search, the same
fetch, the same lookup — burning tokens and latency on a result they already
have. `DedupFilter` gives you a tiny, dependency-free guard that detects those
exact repeats and lets you skip, warn, or raise on them.

- **Zero dependencies** — standard library only.
- **Thread-safe** — guarded by an internal lock, safe to share across worker threads.
- **Order-invariant args** — `{"a": 1, "b": 2}` and `{"b": 2, "a": 1}` hash the same.
- **Fully typed** — ships with a `py.typed` marker.

## Install

```bash
pip install tool-call-dedup-py
```

## Usage

```python
from tool_call_dedup import DedupFilter, DuplicateToolCall

dedup = DedupFilter()

# Raises DuplicateToolCall on the second identical call
dedup.check("search", {"query": "python"})   # OK
dedup.check("search", {"query": "python"})   # raises DuplicateToolCall

# Different args or tools are always allowed
dedup.check("search", {"query": "java"})     # OK — different args
dedup.check("fetch", {"query": "python"})    # OK — different tool

# Non-raising check
if dedup.is_duplicate("search", {"query": "python"}):
    ...

# Record without raising
dedup.record("search", {"q": "go"})

# Wrap a tool function
@dedup.wrap("search")
def search(query=None) -> list[str]:
    ...

# Reset the session
dedup.reset()
print(dedup.seen_count)  # 0
```

### Skip instead of raise

If you would rather skip a repeated call than handle an exception, use the
non-raising `is_duplicate`:

```python
dedup = DedupFilter()

def run_tool(name, args):
    if dedup.is_duplicate(name, args):
        return cached_result_for(name, args)  # already done this session
    dedup.record(name, args)
    return actually_call_tool(name, args)
```

## API

### `DedupFilter()`

A session-scoped, thread-safe duplicate detector. Construct one per session.

| Method | Description |
| --- | --- |
| `check(tool_name, args=None) -> str` | Record the call and return its hash. Raises `DuplicateToolCall` if the exact `(tool_name, args)` pair was already seen. |
| `is_duplicate(tool_name, args=None) -> bool` | Return whether the call was seen before. **Read-only** — does not record. |
| `record(tool_name, args=None) -> str` | Record the call without raising. Returns its hash. |
| `reset() -> None` | Clear all recorded calls. |
| `seen_count` *(property)* | Number of unique calls recorded so far. |
| `wrap(tool_name)` | Decorator that runs `check` on every call to the wrapped function. Positional and keyword arguments are normalized against the function signature, so `f("x")` and `f(query="x")` are treated as the same call. |

`args` defaults to `{}` when omitted or `None`.

### `DuplicateToolCall`

Exception raised by `check` (and `wrap`-decorated functions) on a repeat call.
Attributes:

- `tool_name` — the name passed to `check` / `wrap`.
- `call_hash` — the full 64-character SHA-256 hex digest of the call.

## Notes

- Args are serialized with `json.dumps(sort_keys=True)` for order-invariant hashing,
  so argument values should be JSON-serializable. Non-serializable values fall
  back to `str(...)`, which means two distinct objects with the same `repr` may
  be treated as the same call.
- Hashes are SHA-256; collision probability is negligible for agent session sizes.
- Detection is **exact**: only byte-identical argument values dedupe. Semantically
  equivalent but differently-spelled calls (e.g. `{"q": "Python"}` vs
  `{"q": "python"}`) are treated as distinct.

## Development

Run the test suite with the standard library — no third-party tools required:

```bash
python -m unittest discover -s tests -v
```

## License

MIT
